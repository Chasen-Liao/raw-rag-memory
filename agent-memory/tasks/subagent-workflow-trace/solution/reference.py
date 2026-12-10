#!/usr/bin/env python3
"""Reference solver for CASE-002 (subagent-workflow-trace)."""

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
            "storage",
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
            "GN-CRYS-STOR",
            "--include-tools",
            "--include-workflows",
        ]
    )

    conn = connect_readonly_history(db_path)
    try:
        rows, _ = run_drill_down(
            conn,
            "GN-CRYS-STOR",
            include_tools=True,
            include_workflows=True,
        )
    finally:
        conn.close()

    msgs = [r for r in rows if r["evidence_type"] == "message"]
    tcs = [r for r in rows if r["evidence_type"] == "tool_call"]
    wfs = [r for r in rows if r["evidence_type"] == "workflow"]

    parent_sid = "S-011"
    fix_sid = "S-012"

    changed_files = sorted(
        {
            r["target_path"]
            for r in tcs
            if r["session_id"] == fix_sid
            and r["tool_name"] in {"edit_file", "write_file"}
            and r["target_path"]
        }
    )

    workflows_dict: dict[str, Any] = {}
    for wf in sorted(wfs, key=lambda x: x["workflow_id"]):
        t_json = json.loads(wf["transcript_json"])
        workflows_dict[wf["workflow_id"]] = {
            "agent_type": wf["agent_type"],
            "verdict": wf["verdict"],
            "adopted_items": t_json.get("adopted_items", []),
            "rejected_items": t_json.get("rejected_items", []),
        }

    failed_parent_tcs = [
        {"tool_call_id": r["tool_call_id"], "exit_code": int(r["exit_code"])}
        for r in sorted(tcs, key=lambda x: x["tool_call_id"])
        if r["session_id"] == parent_sid and int(r["exit_code"]) != 0
    ]

    verify_tc = next(
        r["tool_call_id"]
        for r in tcs
        if r["session_id"] == fix_sid and r["tool_name"] == "bash" and int(r["exit_code"]) == 0
    )

    answer: dict[str, Any] = {
        "parent_session_id": parent_sid,
        "fix_session_id": fix_sid,
        "changed_files": changed_files,
        "workflows": workflows_dict,
        "failed_tool_calls_in_parent": failed_parent_tcs,
        "verification_tool_call_id": verify_tc,
        "provenance_message_ids": sorted(m["message_id"] for m in msgs),
    }

    out_path = app_dir / "answer.json"
    out_path.write_text(
        json.dumps(answer, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return answer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-002.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
