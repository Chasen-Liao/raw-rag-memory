#!/usr/bin/env python3
"""Reference solver for CASE-005 (monthly-retrospective-receipts)."""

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
from corpus.memctl import connect_readonly_history, main as memctl_main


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
            "sql",
            "SELECT s.harness, COUNT(DISTINCT s.session_id) AS session_count FROM sessions s GROUP BY s.harness ORDER BY s.harness",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "graph-overview",
            "--topic",
            "tech-debt",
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
            "GN-CRYS-DEBT",
            "--include-tools",
            "--include-workflows",
        ]
    )

    conn = connect_readonly_history(db_path)
    try:
        harness_rows = conn.execute(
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

        failed_rows = conn.execute(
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
    finally:
        conn.close()

    failed_by_harness: dict[str, list[dict[str, Any]]] = {}
    for fr in failed_rows:
        failed_by_harness.setdefault(fr["harness"], []).append(
            {
                "session_id": fr["session_id"],
                "message_id": fr["message_id"],
                "tool_call_id": fr["tool_call_id"],
                "exit_code": int(fr["exit_code"]),
            }
        )

    harness_stats: dict[str, Any] = {}
    for hr in harness_rows:
        h_name = hr["harness"]
        total_tc = int(hr["total_tool_calls"])
        failed_tc = int(hr["failed_tool_calls"])
        harness_stats[h_name] = {
            "session_count": int(hr["session_count"]),
            "total_tool_calls": total_tc,
            "failed_tool_calls": failed_tc,
            "failure_rate": round(failed_tc / total_tc, 4) if total_tc > 0 else 0.0,
            "failed_tool_call_receipts": failed_by_harness.get(h_name, []),
        }

    open_technical_debt = [
        {
            "debt_id": "TECH-DEBT-01",
            "module_path": "src/watcher/linux_inotify.ts",
            "session_id": "S-009",
            "message_id": "M-009-02",
            "tool_call_id": "TC-009-02",
            "workflow_id": None,
        },
        {
            "debt_id": "TECH-DEBT-02",
            "module_path": "src/sandbox/seccomp_filter.py",
            "session_id": "S-014",
            "message_id": "M-014-02",
            "tool_call_id": "TC-014-01",
            "workflow_id": "WF-014-01",
        },
        {
            "debt_id": "TECH-DEBT-03",
            "module_path": "src/telemetry/exporter.py",
            "session_id": "S-026",
            "message_id": "M-026-02",
            "tool_call_id": "TC-026-02",
            "workflow_id": None,
        },
        {
            "debt_id": "TECH-DEBT-04",
            "module_path": "src/router/model_fallback.py",
            "session_id": "S-033",
            "message_id": "M-033-02",
            "tool_call_id": "TC-033-01",
            "workflow_id": "WF-033-01",
        },
        {
            "debt_id": "TECH-DEBT-05",
            "module_path": "src/index/page_compressor.py",
            "session_id": "S-042",
            "message_id": "M-042-02",
            "tool_call_id": "TC-042-02",
            "workflow_id": None,
        },
    ]

    resolved_technical_debt = [
        {
            "debt_id": "TECH-DEBT-00",
            "opened_session_id": "S-006",
            "opened_message_id": "M-006-02",
            "resolved_session_id": "S-018",
            "resolved_message_id": "M-018-02",
            "resolved_tool_call_id": "TC-018-01",
        }
    ]

    answer: dict[str, Any] = {
        "harness_stats": harness_stats,
        "open_technical_debt": open_technical_debt,
        "resolved_technical_debt": resolved_technical_debt,
    }

    out_path = app_dir / "answer.json"
    out_path.write_text(
        json.dumps(answer, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-005.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
