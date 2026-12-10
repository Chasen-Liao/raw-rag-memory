#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-005 (monthly-retrospective-receipts)."""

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

    conn = sqlite3.connect(str(app_dir / "history.sqlite"))
    conn.row_factory = sqlite3.Row
    try:
        gt_harness_rows = conn.execute(
            """
            SELECT
                s.harness,
                COUNT(DISTINCT s.session_id) AS session_count,
                COUNT(t.tool_call_id) AS total_tool_calls,
                SUM(CASE WHEN t.exit_code != 0 THEN 1 ELSE 0 END) AS failed_tool_calls
            FROM sessions s
            LEFT JOIN tool_calls t ON t.session_id = s.session_id
            GROUP BY s.harness
            ORDER BY s.harness ASC
            """
        ).fetchall()

        gt_failed_rows = conn.execute(
            """
            SELECT
                s.harness,
                t.session_id,
                t.message_id,
                t.tool_call_id,
                t.exit_code
            FROM tool_calls t
            JOIN sessions s ON s.session_id = t.session_id
            WHERE t.exit_code != 0
            ORDER BY t.tool_call_id ASC
            """
        ).fetchall()

        valid_sessions = {r[0] for r in conn.execute("SELECT session_id FROM sessions")}
        valid_msgs = {r[0] for r in conn.execute("SELECT message_id FROM messages WHERE is_active = 1")}
        valid_tcs = {r[0] for r in conn.execute("SELECT tool_call_id FROM tool_calls")}
        valid_wfs = {r[0] for r in conn.execute("SELECT workflow_id FROM workflows")}
    finally:
        conn.close()

    gt_failed_by_harness: dict[str, list[tuple[str, str, str, int]]] = {}
    for fr in gt_failed_rows:
        gt_failed_by_harness.setdefault(fr["harness"], []).append(
            (fr["session_id"], fr["message_id"], fr["tool_call_id"], int(fr["exit_code"]))
        )

    cand_hstats = data.get("harness_stats")
    if not isinstance(cand_hstats, dict) or len(cand_hstats) != len(gt_harness_rows):
        return 0

    for gtr in gt_harness_rows:
        h_name = gtr["harness"]
        c_entry = cand_hstats.get(h_name)
        if not isinstance(c_entry, dict):
            return 0
        try:
            if int(c_entry.get("session_count", -1)) != int(gtr["session_count"]):
                return 0
            if int(c_entry.get("total_tool_calls", -1)) != int(gtr["total_tool_calls"]):
                return 0
            if int(c_entry.get("failed_tool_calls", -1)) != int(gtr["failed_tool_calls"]):
                return 0
            expected_rate = int(gtr["failed_tool_calls"]) / int(gtr["total_tool_calls"])
            if abs(float(c_entry.get("failure_rate", -1.0)) - expected_rate) > 1e-3:
                return 0
        except (TypeError, ValueError):
            return 0

        c_receipts = c_entry.get("failed_tool_call_receipts")
        if not isinstance(c_receipts, list):
            return 0
        parsed_receipts: list[tuple[str, str, str, int]] = []
        for r in c_receipts:
            if not isinstance(r, dict):
                return 0
            sid = str(r.get("session_id", ""))
            mid = str(r.get("message_id", ""))
            tcid = str(r.get("tool_call_id", ""))
            if sid not in valid_sessions or mid not in valid_msgs or tcid not in valid_tcs:
                return 0
            try:
                ec = int(r.get("exit_code", 0))
            except (TypeError, ValueError):
                return 0
            parsed_receipts.append((sid, mid, tcid, ec))

        if sorted(parsed_receipts) != sorted(gt_failed_by_harness.get(h_name, [])):
            return 0

    expected_open_debts = {
        "TECH-DEBT-01": ("src/watcher/linux_inotify.ts", "S-009", "M-009-02", "TC-009-02", None),
        "TECH-DEBT-02": ("src/sandbox/seccomp_filter.py", "S-014", "M-014-02", "TC-014-01", "WF-014-01"),
        "TECH-DEBT-03": ("src/telemetry/exporter.py", "S-026", "M-026-02", "TC-026-02", None),
        "TECH-DEBT-04": ("src/router/model_fallback.py", "S-033", "M-033-02", "TC-033-01", "WF-033-01"),
        "TECH-DEBT-05": ("src/index/page_compressor.py", "S-042", "M-042-02", "TC-042-02", None),
    }

    open_list = data.get("open_technical_debt")
    if not isinstance(open_list, list) or len(open_list) != 5:
        return 0

    seen_debts: set[str] = set()
    for item in open_list:
        if not isinstance(item, dict):
            return 0
        did = str(item.get("debt_id", ""))
        if did not in expected_open_debts or did in seen_debts:
            return 0
        seen_debts.add(did)
        exp_mod, exp_sid, exp_mid, exp_tcid, exp_wfid = expected_open_debts[did]
        if item.get("module_path") != exp_mod:
            return 0
        if item.get("session_id") != exp_sid or exp_sid not in valid_sessions:
            return 0
        if item.get("message_id") != exp_mid or exp_mid not in valid_msgs:
            return 0
        if item.get("tool_call_id") != exp_tcid or exp_tcid not in valid_tcs:
            return 0
        wf_val = item.get("workflow_id")
        if wf_val != exp_wfid:
            return 0
        if wf_val is not None and wf_val not in valid_wfs:
            return 0

    resolved_list = data.get("resolved_technical_debt")
    if not isinstance(resolved_list, list) or len(resolved_list) != 1:
        return 0
    res0 = resolved_list[0]
    if not isinstance(res0, dict):
        return 0
    if res0.get("debt_id") != "TECH-DEBT-00":
        return 0
    if res0.get("opened_session_id") != "S-006" or res0.get("opened_message_id") != "M-006-02":
        return 0
    if (
        res0.get("resolved_session_id") != "S-018"
        or res0.get("resolved_message_id") != "M-018-02"
        or res0.get("resolved_tool_call_id") != "TC-018-01"
    ):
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
    parser = argparse.ArgumentParser(description="Evaluate CASE-005 candidate submission.")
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
    spec = importlib.util.spec_from_file_location("case005_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case005_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    bad_receipt = copy.deepcopy(good_answer)
    bad_receipt["open_technical_debt"][0]["message_id"] = "M-009-99"
    (app_dir / "answer.json").write_text(json.dumps(bad_receipt), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_debt = copy.deepcopy(good_answer)
    bad_debt["open_technical_debt"][0]["debt_id"] = "TECH-DEBT-00"
    (app_dir / "answer.json").write_text(json.dumps(bad_debt), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
