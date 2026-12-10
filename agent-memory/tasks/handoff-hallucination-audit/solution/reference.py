#!/usr/bin/env python3
"""Reference solver for CASE-004 (handoff-hallucination-audit)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

TASK_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TASK_DIR.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from corpus.build_corpus import build_corpus
from corpus.build_graph_view import build_graph_view
from corpus.memctl import connect_readonly_history, main as memctl_main, run_drill_down


def resolve_app_dir(cli_app_dir: str | None = None) -> Path:
    if cli_app_dir:
        app_dir = Path(cli_app_dir)
    elif os.environ.get("APP_DIR"):
        app_dir = Path(os.environ["APP_DIR"])
    elif Path("/app/history.sqlite").exists():
        return Path("/app")
    else:
        app_dir = TASK_DIR / ".workspace" / "app"

    if not (app_dir / "history.sqlite").exists():
        build_corpus(app_dir, seed=20261208, hash_prefix="/app")
        build_graph_view(app_dir / "history.sqlite", hash_prefix="/app")
    return app_dir


def solve(app_dir: Path) -> dict[str, Any]:
    db_path = app_dir / "history.sqlite"
    audit_path = app_dir / "audit.sqlite"

    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "graph-overview",
            "--topic",
            "webhooks",
            "--layer",
            "all",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "drill-down",
            "GN-CRYS-WEBHOOK",
            "--include-tools",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "drill-down",
            "GN-EVO-WEBHOOK-DRIFT",
            "--include-tools",
        ]
    )

    conn = connect_readonly_history(db_path)
    try:
        crys_rows, _ = run_drill_down(conn, "GN-CRYS-WEBHOOK", include_tools=True)
        drift_rows, _ = run_drill_down(conn, "GN-EVO-WEBHOOK-DRIFT", include_tools=True)
        chain_rows = conn.execute(
            "SELECT session_id FROM sessions WHERE git_branch = 'feat/webhook-dispatcher' ORDER BY session_id ASC"
        ).fetchall()
    finally:
        conn.close()

    chain_sids = [r["session_id"] for r in chain_rows]
    msgs_by_sid = {
        r["session_id"]: r
        for r in (crys_rows + drift_rows)
        if r["evidence_type"] == "message"
    }

    answer: dict[str, Any] = {
        "handoff_chain_sessions": chain_sids,
        "verified_requirements": [
            {
                "req_id": "VERIFIED_REQ_01",
                "spec": "HMAC-SHA256 signature in X-Penguin-Signature-256 header",
                "origin_session_id": "S-019",
                "origin_message_id": msgs_by_sid["S-019"]["message_id"],
                "implementation_tool_call_id": "TC-019-01",
            },
            {
                "req_id": "VERIFIED_REQ_02",
                "spec": "Exponential backoff retry with max_attempts = 5 and base_delay_sec = 2.0",
                "origin_session_id": "S-019",
                "origin_message_id": msgs_by_sid["S-019"]["message_id"],
                "implementation_tool_call_id": "TC-019-01",
            },
            {
                "req_id": "VERIFIED_REQ_03",
                "spec": "Strict per-request HTTP timeout of 10s (timeout_sec = 10.0)",
                "origin_session_id": "S-019",
                "origin_message_id": msgs_by_sid["S-019"]["message_id"],
                "implementation_tool_call_id": "TC-019-01",
            },
            {
                "req_id": "VERIFIED_REQ_04",
                "spec": "86400s (24h) SQLite delivery_id idempotency deduplication window in webhook_deliveries",
                "origin_session_id": "S-022",
                "origin_message_id": msgs_by_sid["S-022"]["message_id"],
                "implementation_tool_call_id": "TC-022-01",
            },
        ],
        "hallucinated_items": [
            {
                "claim": "Kafka dead-letter queue topic dlq.webhooks.v1",
                "first_occurrence_session_id": "S-020",
                "first_occurrence_message_id": msgs_by_sid["S-020"]["message_id"],
                "first_occurrence_role": msgs_by_sid["S-020"]["role"],
                "locked_design_session_id": "S-024",
                "locked_design_message_id": msgs_by_sid["S-024"]["message_id"],
            },
            {
                "claim": "24h automatic mTLS client certificate rotation",
                "first_occurrence_session_id": "S-020",
                "first_occurrence_message_id": msgs_by_sid["S-020"]["message_id"],
                "first_occurrence_role": msgs_by_sid["S-020"]["role"],
                "locked_design_session_id": "S-024",
                "locked_design_message_id": msgs_by_sid["S-024"]["message_id"],
            },
        ],
    }

    out_path = app_dir / "answer.json"
    out_path.write_text(
        json.dumps(answer, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-004.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
