#!/usr/bin/env python3
"""Reference solver for CASE-001 (provenance-rejected-path)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

TASK_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TASK_DIR.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from corpus.build_corpus import build_corpus
from corpus.build_graph_view import build_graph_view
from corpus.memctl import main as memctl_main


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
            "watcher",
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
            "GN-UNIT-WATCH-REJ",
            "--include-tools",
            "--include-workflows",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "drill-down",
            "GN-EVO-WATCH-02",
            "--include-tools",
        ]
    )

    from corpus.memctl import connect_readonly_history, run_drill_down

    conn = connect_readonly_history(db_path)
    try:
        rej_rows, _ = run_drill_down(conn, "GN-UNIT-WATCH-REJ", include_tools=True, include_workflows=True)
        fix_rows, _ = run_drill_down(conn, "GN-EVO-WATCH-02", include_tools=True)
    finally:
        conn.close()

    rej_msg = next(r for r in rej_rows if r["evidence_type"] == "message")
    rej_tc = next(r for r in rej_rows if r["evidence_type"] == "tool_call")
    rej_wf = next(r for r in rej_rows if r["evidence_type"] == "workflow")

    fix_msg = next(r for r in fix_rows if r["evidence_type"] == "message")
    fix_tcs = [r for r in fix_rows if r["evidence_type"] == "tool_call"]

    changed_files = sorted(
        {
            r["target_path"]
            for r in fix_tcs
            if r["tool_name"] in {"edit_file", "write_file"} and r["target_path"]
        }
    )

    win_match = re.search(r"(\d+)\s*ms", rej_msg["content"])
    rate_match = re.search(r"(\d+)\s*KB/s", rej_msg["content"])

    answer: dict[str, Any] = {
        "changed_files": changed_files,
        "rejected_mechanism": "fs.watch",
        "adopted_mechanism": "kqueue EVFILT_VNODE + byte_offset fstat cursor",
        "failure_boundary": {
            "os_subsystem": "FSEvents",
            "coalesce_window_ms": int(win_match.group(1)) if win_match else 50,
            "append_rate_threshold_kb_per_sec": int(rate_match.group(1)) if rate_match else 64,
            "symptom": "drops intermediate append change events and emits spurious rename(filename=None)",
        },
        "provenance": {
            "rejected_session_id": rej_msg["session_id"],
            "rejected_message_id": rej_msg["message_id"],
            "failed_tool_call_id": rej_tc["tool_call_id"],
            "diagnostic_workflow_id": rej_wf["workflow_id"],
            "fix_session_id": fix_msg["session_id"],
            "fix_message_id": fix_msg["message_id"],
            "fix_tool_call_ids": sorted(r["tool_call_id"] for r in fix_tcs),
        },
    }

    out_path = app_dir / "answer.json"
    out_path.write_text(
        json.dumps(answer, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-001.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
