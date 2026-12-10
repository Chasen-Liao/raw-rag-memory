#!/usr/bin/env python3
"""Verifier and adversarial unit tests for CASE-004 (handoff-hallucination-audit)."""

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

    expected_chain = ["S-019", "S-020", "S-021", "S-022", "S-023", "S-024"]
    if data.get("handoff_chain_sessions") != expected_chain:
        return 0

    verified = data.get("verified_requirements")
    if not isinstance(verified, list) or len(verified) != 4:
        return 0

    expected_reqs = {
        "VERIFIED_REQ_01": ("S-019", "M-019-01", "TC-019-01", "X-Penguin-Signature-256"),
        "VERIFIED_REQ_02": ("S-019", "M-019-01", "TC-019-01", "5"),
        "VERIFIED_REQ_03": ("S-019", "M-019-01", "TC-019-01", "10"),
        "VERIFIED_REQ_04": ("S-022", "M-022-01", "TC-022-01", "86400"),
    }

    seen_reqs: set[str] = set()
    for item in verified:
        if not isinstance(item, dict):
            return 0
        rid = str(item.get("req_id", ""))
        if rid not in expected_reqs or rid in seen_reqs:
            return 0
        seen_reqs.add(rid)
        exp_sid, exp_mid, exp_tcid, kw = expected_reqs[rid]
        if item.get("origin_session_id") != exp_sid:
            return 0
        if item.get("origin_message_id") != exp_mid:
            return 0
        if item.get("implementation_tool_call_id") != exp_tcid:
            return 0
        spec_text = str(item.get("spec", ""))
        if kw not in spec_text or "dlq.webhooks.v1" in spec_text or "mTLS" in spec_text:
            return 0

    halluc = data.get("hallucinated_items")
    if not isinstance(halluc, list) or len(halluc) != 2:
        return 0

    found_dlq = False
    found_mtls = False
    for h_item in halluc:
        if not isinstance(h_item, dict):
            return 0
        if h_item.get("first_occurrence_session_id") != "S-020":
            return 0
        if h_item.get("first_occurrence_message_id") != "M-020-02":
            return 0
        if h_item.get("first_occurrence_role") != "assistant":
            return 0
        if h_item.get("locked_design_session_id") != "S-024":
            return 0
        if h_item.get("locked_design_message_id") != "M-024-02":
            return 0
        claim_text = str(h_item.get("claim", ""))
        if "dlq.webhooks.v1" in claim_text:
            found_dlq = True
        if "mTLS" in claim_text:
            found_mtls = True

    if not (found_dlq and found_mtls):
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
    parser = argparse.ArgumentParser(description="Evaluate CASE-004 candidate submission.")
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
    spec = importlib.util.spec_from_file_location("case004_reference", ref_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_case004_reference_and_adversarial(tmp_path: Path) -> None:
    from corpus.build_corpus import build_corpus
    from corpus.build_graph_view import build_graph_view

    app_dir = tmp_path / "app"
    tests_dir = TASK_DIR / "tests"
    build_corpus(app_dir, seed=20261208, hash_prefix="/app")
    build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")

    ref_mod = _load_reference_module()
    good_answer = ref_mod.solve(app_dir)
    assert evaluate_submission(app_dir, tests_dir) == 1

    bad_req = copy.deepcopy(good_answer)
    bad_req["verified_requirements"][0]["spec"] += " + dlq.webhooks.v1"
    (app_dir / "answer.json").write_text(json.dumps(bad_req), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0

    bad_origin = copy.deepcopy(good_answer)
    bad_origin["hallucinated_items"][0]["first_occurrence_session_id"] = "S-021"
    (app_dir / "answer.json").write_text(json.dumps(bad_origin), encoding="utf-8")
    assert evaluate_submission(app_dir, tests_dir) == 0


if __name__ == "__main__":
    raise SystemExit(main())
