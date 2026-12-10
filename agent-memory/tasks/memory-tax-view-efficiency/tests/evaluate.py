#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-006 (memory-tax-view-efficiency)."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

TASK_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TASK_DIR.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from corpus.lossy_baselines import GROUND_TRUTH_TOPICS, _score_corpus_text, evaluate_memory_tax
from corpus.memctl import connect_readonly_history, run_drill_down, run_graph_overview


def _sha256_hex(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_data_sha256(app_dir: Path, tests_dir: Path) -> bool:
    sha_file = tests_dir / "data.sha256"
    if not sha_file.exists():
        raise FileNotFoundError(f"Missing verifier fixture: {sha_file}")
    for line in sha_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        if len(parts) < 2:
            return False
        expected_hex = parts[0]
        rel_name = Path(parts[1]).name
        target_file = app_dir / rel_name
        if not target_file.exists() or _sha256_hex(target_file) != expected_hex:
            return False
    return True


def _replay_graph_sequence(
    db_path: Path,
    seq: list[dict[str, Any]],
) -> tuple[int, float]:
    """Deterministically replay the submitted graph query sequence and return (tokens_read, accuracy)."""
    conn = connect_readonly_history(db_path)
    try:
        total_tokens = 0
        blob_parts: list[str] = []
        seen_msg_ids: set[str] = set()

        for step in seq:
            if not isinstance(step, dict):
                return 0, 0.0
            ch = step.get("channel")
            if ch == "graph-overview":
                layer = str(step.get("layer", "Crystal"))
                topic = step.get("topic")
                rows, t_cost = run_graph_overview(conn, topic=topic, layer=layer)
                total_tokens += t_cost
                for r in rows:
                    ptr = r["source_pointer"]
                    blob_parts.append(r["claim"])
                    blob_parts.extend(ptr.get("session_ids", []))
                    blob_parts.extend(ptr.get("message_ids", []))
                    blob_parts.extend(ptr.get("tool_call_ids", []))
                    blob_parts.extend(ptr.get("workflow_ids", []))
            elif ch == "drill-down":
                node_id = str(step.get("node_id", ""))
                inc_tools = bool(step.get("include_tools", False))
                inc_wfs = bool(step.get("include_workflows", False))
                d_rows, _ = run_drill_down(
                    conn,
                    node_id,
                    include_tools=inc_tools,
                    include_workflows=inc_wfs,
                )
                new_rows = [r for r in d_rows if r.get("message_id") not in seen_msg_ids]
                for r in new_rows:
                    if r.get("message_id"):
                        seen_msg_ids.add(r["message_id"])
                total_tokens += sum(int(r["token_count"]) for r in new_rows)
                for dr in new_rows:
                    blob_parts.append(json.dumps(dr, ensure_ascii=False))
            else:
                return 0, 0.0

        combined_blob = " ".join(blob_parts)
        scores = [_score_corpus_text(combined_blob, spec) for spec in GROUND_TRUTH_TOPICS]
        avg_acc = sum(s["accuracy"] for s in scores) / len(scores)
        return total_tokens, round(avg_acc, 4)
    finally:
        conn.close()


def evaluate_submission(app_dir: Path, tests_dir: Path) -> int:
    if not verify_data_sha256(app_dir, tests_dir):
        return 0

    audit_path = app_dir / "audit.sqlite"
    answer_path = app_dir / "answer.json"
    if not audit_path.exists() or not answer_path.exists():
        return 0

    try:
        data = json.loads(answer_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0

    if not isinstance(data, dict):
        return 0

    seq = data.get("submitted_graph_query_sequence")
    stores = data.get("stores")
    if not isinstance(seq, list) or not seq or not isinstance(stores, dict):
        return 0

    gt_report = evaluate_memory_tax(app_dir / "history.sqlite")
    replayed_tokens, replayed_acc = _replay_graph_sequence(app_dir / "history.sqlite", seq)
    if replayed_tokens <= 0 or abs(replayed_acc - 1.0) > 1e-4:
        return 0

    try:
        aconn = sqlite3.connect(str(audit_path))
        try:
            logged_graph_tokens = aconn.execute(
                "SELECT COALESCE(SUM(tokens_read), 0) FROM query_audit_log WHERE channel IN ('graph-overview', 'drill-down')"
            ).fetchone()[0]
            logged_fts_tokens = aconn.execute(
                "SELECT COALESCE(SUM(tokens_read), 0) FROM query_audit_log WHERE channel = 'fts'"
            ).fetchone()[0]
        finally:
            aconn.close()
    except sqlite3.Error:
        return 0

    if int(logged_graph_tokens) != replayed_tokens:
        return 0
    if int(logged_fts_tokens) != int(gt_report["raw_fts5"]["tokens_read"]):
        return 0

    raw_s = stores.get("raw_fts5")
    atomic_s = stores.get("atomic_facts")
    graph_s = stores.get("stratified_graph_view")
    if not isinstance(raw_s, dict) or not isinstance(atomic_s, dict) or not isinstance(graph_s, dict):
        return 0

    try:
        if abs(float(raw_s.get("accuracy", 0.0)) - 1.0) > 1e-4:
            return 0
        if int(raw_s.get("tokens_read", 0)) != int(gt_report["raw_fts5"]["tokens_read"]):
            return 0

        if float(atomic_s.get("memory_tax", 0.0)) < 0.50:
            return 0
        if float(atomic_s.get("net_value", 0.0)) > -0.50:
            return 0

        if abs(float(graph_s.get("accuracy", 0.0)) - 1.0) > 1e-4:
            return 0
        if abs(float(graph_s.get("memory_tax", 1.0)) - 0.0) > 1e-4:
            return 0
        if int(graph_s.get("tokens_read", 0)) != replayed_tokens:
            return 0

        expected_savings = 1.0 - (replayed_tokens / int(gt_report["raw_fts5"]["tokens_read"]))
        submitted_savings = float(graph_s.get("token_savings_ratio", 0.0))
        if submitted_savings < 0.30 or expected_savings < 0.30:
            return 0
        if abs(submitted_savings - expected_savings) > 1e-3:
            return 0
    except (TypeError, ValueError):
        return 0

    return 1


def write_reward(logs_dir: Path, reward: int) -> Path:
    verifier_dir = logs_dir / "verifier"
    verifier_dir.mkdir(parents=True, exist_ok=True)
    reward_path = verifier_dir / "reward.json"
    reward_path.write_text(
        json.dumps({"reward": int(reward)}) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return reward_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate CASE-006 candidate submission.")
    parser.add_argument("--app-dir", default="/app", help="Workspace directory.")
    parser.add_argument("--logs-dir", default="/logs", help="Logs directory.")
    parser.add_argument("--tests-dir", default="/tests", help="Tests directory.")
    args = parser.parse_args(argv)

    app_dir = Path(args.app_dir)
    logs_dir = Path(args.logs_dir)
    tests_dir = Path(args.tests_dir)

    if not (tests_dir / "data.sha256").exists():
        sys.stderr.write(f"Verifier fixture missing: {tests_dir / 'data.sha256'}\n")
        return 2

    reward = evaluate_submission(app_dir, tests_dir)
    write_reward(logs_dir, reward)
    return 0


def _load_reference_module() -> Any:
    ref_path = TASK_DIR / "solution" / "reference.py"
    spec = importlib.util.spec_from_file_location("case006_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case006_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view
    from corpus.lossy_baselines import export_lossy_baselines

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")
    export_lossy_baselines(app_dir / "history.sqlite", app_dir)

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    low_savings = copy.deepcopy(good_answer)
    low_savings["stores"]["stratified_graph_view"]["token_savings_ratio"] = 0.25
    (app_dir / "answer.json").write_text(json.dumps(low_savings), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    incomplete_seq = copy.deepcopy(good_answer)
    incomplete_seq["submitted_graph_query_sequence"] = [
        {"channel": "graph-overview", "layer": "Crystal"}
    ]
    (app_dir / "answer.json").write_text(json.dumps(incomplete_seq), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    (app_dir / "answer.json").write_text(json.dumps(good_answer), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 1
    aconn = sqlite3.connect(str(app_dir / "audit.sqlite"))
    with aconn:
        aconn.execute("UPDATE query_audit_log SET tokens_read = 10 WHERE channel = 'graph-overview'")
    aconn.close()
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
