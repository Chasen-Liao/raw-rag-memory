#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-001 (provenance-rejected-path)."""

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

    changed_files = data.get("changed_files")
    if not isinstance(changed_files, list):
        return 0
    if set(changed_files) != {"src/watcher/file_watcher.ts", "src/watcher/fsevents_adapter.ts"}:
        return 0

    rejected_mech = str(data.get("rejected_mechanism", ""))
    adopted_mech = str(data.get("adopted_mechanism", "")).lower()
    if "fs.watch" not in rejected_mech:
        return 0
    if "kqueue" not in adopted_mech or "byte_offset" not in adopted_mech:
        return 0

    fb = data.get("failure_boundary")
    if not isinstance(fb, dict):
        return 0
    if fb.get("os_subsystem") != "FSEvents":
        return 0
    try:
        if int(fb.get("coalesce_window_ms", -1)) != 50:
            return 0
        if int(fb.get("append_rate_threshold_kb_per_sec", -1)) != 64:
            return 0
    except (TypeError, ValueError):
        return 0
    symptom = str(fb.get("symptom", "")).lower()
    if "rename" not in symptom or "drop" not in symptom:
        return 0

    prov = data.get("provenance")
    if not isinstance(prov, dict):
        return 0

    conn = sqlite3.connect(str(app_dir / "history.sqlite"))
    try:
        valid_sessions = {r[0] for r in conn.execute("SELECT session_id FROM sessions")}
        valid_msgs = {r[0] for r in conn.execute("SELECT message_id FROM messages WHERE is_active = 1")}
        valid_tcs = {r[0] for r in conn.execute("SELECT tool_call_id FROM tool_calls")}
        valid_wfs = {r[0] for r in conn.execute("SELECT workflow_id FROM workflows")}
    finally:
        conn.close()

    if prov.get("rejected_session_id") != "S-003" or "S-003" not in valid_sessions:
        return 0
    if prov.get("rejected_message_id") != "M-003-04" or "M-003-04" not in valid_msgs:
        return 0
    if prov.get("failed_tool_call_id") != "TC-003-02" or "TC-003-02" not in valid_tcs:
        return 0
    if prov.get("diagnostic_workflow_id") != "WF-003-01" or "WF-003-01" not in valid_wfs:
        return 0
    if prov.get("fix_session_id") != "S-004" or "S-004" not in valid_sessions:
        return 0
    if prov.get("fix_message_id") not in {"M-004-02", "M-004-04"}:
        return 0

    fix_tcs = prov.get("fix_tool_call_ids")
    if not isinstance(fix_tcs, list):
        return 0
    if set(fix_tcs) != {"TC-004-01", "TC-004-02", "TC-004-03"}:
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
    parser = argparse.ArgumentParser(description="Evaluate CASE-001 candidate submission.")
    parser.add_argument("--app-dir", default="/app", help="Workspace directory containing history.sqlite and answer.json.")
    parser.add_argument("--logs-dir", default="/logs", help="Logs directory for verifier/reward.json.")
    parser.add_argument("--tests-dir", default="/tests", help="Tests directory containing data.sha256.")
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
    spec = importlib.util.spec_from_file_location("case001_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case001_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    bad_rationale = copy.deepcopy(good_answer)
    bad_rationale["failure_boundary"]["append_rate_threshold_kb_per_sec"] = 128
    (app_dir / "answer.json").write_text(json.dumps(bad_rationale), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_session = copy.deepcopy(good_answer)
    bad_session["provenance"]["rejected_session_id"] = "S-999"
    (app_dir / "answer.json").write_text(json.dumps(bad_session), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_files = copy.deepcopy(good_answer)
    bad_files["changed_files"].append("tests/unit/mock_fs_watch.ts")
    (app_dir / "answer.json").write_text(json.dumps(bad_files), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    (app_dir / "answer.json").write_text(json.dumps(good_answer), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 1
    with (app_dir / "history.sqlite").open("ab") as f:
        f.write(b"\x00")
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
