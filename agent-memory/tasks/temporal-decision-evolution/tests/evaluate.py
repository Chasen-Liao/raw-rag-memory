#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-003 (temporal-decision-evolution)."""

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


def verify_audit_log(audit_db_path: Path) -> bool:
    if not audit_db_path.exists():
        return False
    try:
        conn = sqlite3.connect(str(audit_db_path))
        try:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(tokens_read), 0) FROM query_audit_log"
            ).fetchone()
            return bool(row and int(row[0]) >= 1 and int(row[1]) > 0)
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def evaluate_submission(app_dir: Path, tests_dir: Path) -> int:
    if not verify_data_sha256(app_dir, tests_dir):
        return 0
    if not verify_audit_log(app_dir / "audit.sqlite"):
        return 0

    answer_path = app_dir / "answer.json"
    if not answer_path.exists():
        return 0

    try:
        data = json.loads(answer_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0

    if not isinstance(data, dict):
        return 0

    active = data.get("active_state_as_of_july_2026")
    if not isinstance(active, dict):
        return 0

    core_engine = str(active.get("core_engine", ""))
    if "DiskANN" not in core_engine or "FTS5" not in core_engine or "HNSW" in core_engine:
        return 0

    try:
        if abs(float(active.get("standard_tier_base_fee_usd", -1.0)) - 15.0) > 1e-6:
            return 0
        if abs(float(active.get("standard_tier_usage_rate_per_1m_tokens_usd", -1.0)) - 0.80) > 1e-6:
            return 0
        if int(active.get("standard_tier_max_chunks", -1)) != 5000000:
            return 0
        if abs(float(active.get("enterprise_byok_min_commit_usd", -1.0)) - 450.0) > 1e-6:
            return 0
        if int(active.get("enterprise_byok_burst_chunks", -1)) != 15000000:
            return 0
    except (TypeError, ValueError):
        return 0

    comp = str(active.get("enterprise_page_compression", "")).lower()
    if "zstd" not in comp or "3" not in comp:
        return 0

    timeline = data.get("timeline")
    if not isinstance(timeline, list) or len(timeline) != 4:
        return 0

    expected_stages = [
        ("v1", "2026-04", "S-005", "M-005-02", "superseded", "baseline"),
        ("v2", "2026-05", "S-016", "M-016-02", "active", "replaces"),
        ("v2_confirmation", "2026-06", "S-027", "M-027-02", "active", "confirms"),
        ("v3", "2026-07", "S-038", "M-038-02", "active", "enriches"),
    ]

    for item, (stage, month, sid, mid, status, rel_prefix) in zip(timeline, expected_stages):
        if not isinstance(item, dict):
            return 0
        if item.get("stage") != stage:
            return 0
        if item.get("month") != month:
            return 0
        if item.get("session_id") != sid:
            return 0
        if item.get("message_id") != mid:
            return 0
        if item.get("status") != status:
            return 0
        if not str(item.get("relation_to_prior", "")).startswith(rel_prefix):
            return 0

    conf_stage = timeline[2]
    if conf_stage.get("tool_call_id") != "TC-027-01":
        return 0
    if conf_stage.get("workflow_id") != "WF-027-01":
        return 0
    if conf_stage.get("rejected_alternative") != "Qdrant":
        return 0
    try:
        if abs(float(conf_stage.get("p99_latency_ms", -1.0)) - 18.4) > 1e-3:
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
    parser = argparse.ArgumentParser(description="Evaluate CASE-003 candidate submission.")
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
    spec = importlib.util.spec_from_file_location("case003_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case003_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    bad_v1 = copy.deepcopy(good_answer)
    bad_v1["active_state_as_of_july_2026"]["core_engine"] = "in-memory HNSW"
    bad_v1["active_state_as_of_july_2026"]["standard_tier_base_fee_usd"] = 29.0
    (app_dir / "answer.json").write_text(json.dumps(bad_v1), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_overwrite = copy.deepcopy(good_answer)
    bad_overwrite["active_state_as_of_july_2026"]["standard_tier_base_fee_usd"] = 450.0
    (app_dir / "answer.json").write_text(json.dumps(bad_overwrite), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_timeline = copy.deepcopy(good_answer)
    bad_timeline["timeline"][0]["status"] = "active"
    (app_dir / "answer.json").write_text(json.dumps(bad_timeline), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
