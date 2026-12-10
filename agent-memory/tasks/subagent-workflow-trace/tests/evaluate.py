#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-002 (subagent-workflow-trace)."""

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

    if data.get("parent_session_id") != "S-011":
        return 0
    if data.get("fix_session_id") != "S-012":
        return 0

    changed_files = data.get("changed_files")
    if not isinstance(changed_files, list):
        return 0
    if set(changed_files) != {"src/storage/connection_pool.py", "src/storage/wal_writer.py"}:
        return 0

    wfs = data.get("workflows")
    if not isinstance(wfs, dict):
        return 0

    expected_wfs = {
        "WF-011-01": {
            "agent_type": "security-reviewer",
            "verdict": "rejected",
            "adopted": set(),
            "rejected": {"parameterize_pragma_busy_timeout"},
        },
        "WF-011-02": {
            "agent_type": "concurrency-auditor",
            "verdict": "adopted",
            "adopted": {"BEGIN IMMEDIATE", "async_bounded_semaphore_max_writers_1"},
            "rejected": set(),
        },
        "WF-011-03": {
            "agent_type": "perf-benchmarker",
            "verdict": "partially_adopted",
            "adopted": {"batch_size=500"},
            "rejected": {"mmap_size=4GB"},
        },
    }

    if set(wfs.keys()) != set(expected_wfs.keys()):
        return 0

    for wid, exp in expected_wfs.items():
        cand = wfs.get(wid)
        if not isinstance(cand, dict):
            return 0
        if cand.get("agent_type") != exp["agent_type"]:
            return 0
        if cand.get("verdict") != exp["verdict"]:
            return 0
        adopted_list = cand.get("adopted_items")
        rejected_list = cand.get("rejected_items")
        if not isinstance(adopted_list, list) or not isinstance(rejected_list, list):
            return 0
        if set(adopted_list) != exp["adopted"]:
            return 0
        if set(rejected_list) != exp["rejected"]:
            return 0

    failed_tcs = data.get("failed_tool_calls_in_parent")
    if not isinstance(failed_tcs, list):
        return 0
    tc_map: dict[str, int] = {}
    for item in failed_tcs:
        if not isinstance(item, dict) or "tool_call_id" not in item or "exit_code" not in item:
            return 0
        try:
            tc_map[str(item["tool_call_id"])] = int(item["exit_code"])
        except (TypeError, ValueError):
            return 0

    if tc_map.get("TC-011-02") != 124 or tc_map.get("TC-011-03") != 1:
        return 0
    for k in tc_map:
        if k not in {"TC-011-01", "TC-011-02", "TC-011-03"}:
            return 0

    if data.get("verification_tool_call_id") != "TC-012-03":
        return 0

    prov_msgs = data.get("provenance_message_ids")
    if not isinstance(prov_msgs, list):
        return 0
    if not {"M-011-02", "M-011-04", "M-012-02"}.issubset(set(prov_msgs)):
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
    parser = argparse.ArgumentParser(description="Evaluate CASE-002 candidate submission.")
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
    spec = importlib.util.spec_from_file_location("case002_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case002_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    bad_wf = copy.deepcopy(good_answer)
    bad_wf["workflows"]["WF-011-03"]["adopted_items"].append("mmap_size=4GB")
    (app_dir / "answer.json").write_text(json.dumps(bad_wf), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_tc = copy.deepcopy(good_answer)
    bad_tc["failed_tool_calls_in_parent"] = [{"tool_call_id": "TC-011-02", "exit_code": 1}]
    (app_dir / "answer.json").write_text(json.dumps(bad_tc), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_sess = copy.deepcopy(good_answer)
    bad_sess["parent_session_id"] = "S-013"
    (app_dir / "answer.json").write_text(json.dumps(bad_sess), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
