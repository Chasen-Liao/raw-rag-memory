#!/usr/bin/env python3
"""Reference solver for CASE-003 (temporal-decision-evolution)."""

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
            "context-engine",
            "--layer",
            "Evolution",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "graph-walk",
            "GN-EVO-INDEX-V2",
            "--depth",
            "1",
        ]
    )
    memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "drill-down",
            "GN-TRACE-INDEX-BENCH",
            "--include-tools",
            "--include-workflows",
        ]
    )

    conn = connect_readonly_history(db_path)
    try:
        rows, _ = run_drill_down(
            conn,
            "GN-TRACE-INDEX-BENCH",
            include_tools=True,
            include_workflows=True,
        )
    finally:
        conn.close()

    msgs_by_sid = {
        r["session_id"]: r["message_id"]
        for r in rows
        if r["evidence_type"] == "message"
    }
    bench_tc = next(
        r for r in rows if r["evidence_type"] == "tool_call" and r["session_id"] == "S-027"
    )
    bench_wf = next(
        r for r in rows if r["evidence_type"] == "workflow" and r["session_id"] == "S-027"
    )
    wf_json = json.loads(bench_wf["transcript_json"])

    answer: dict[str, Any] = {
        "active_state_as_of_july_2026": {
            "core_engine": "DiskANN + SQLite FTS5 hybrid (RRF k=60)",
            "standard_tier_base_fee_usd": 15.0,
            "standard_tier_usage_rate_per_1m_tokens_usd": 0.80,
            "standard_tier_max_chunks": 5000000,
            "enterprise_byok_min_commit_usd": 450.0,
            "enterprise_byok_burst_chunks": 15000000,
            "enterprise_page_compression": "zstd level 3",
        },
        "timeline": [
            {
                "stage": "v1",
                "month": "2026-04",
                "session_id": "S-005",
                "message_id": msgs_by_sid["S-005"],
                "status": "superseded",
                "relation_to_prior": "baseline",
            },
            {
                "stage": "v2",
                "month": "2026-05",
                "session_id": "S-016",
                "message_id": msgs_by_sid["S-016"],
                "status": "active",
                "relation_to_prior": "replaces v1",
            },
            {
                "stage": "v2_confirmation",
                "month": "2026-06",
                "session_id": "S-027",
                "message_id": msgs_by_sid["S-027"],
                "tool_call_id": bench_tc["tool_call_id"],
                "workflow_id": bench_wf["workflow_id"],
                "status": "active",
                "relation_to_prior": "confirms v2",
                "rejected_alternative": "Qdrant",
                "p99_latency_ms": float(wf_json["diskann_fts5_p99_ms"]),
            },
            {
                "stage": "v3",
                "month": "2026-07",
                "session_id": "S-038",
                "message_id": msgs_by_sid["S-038"],
                "status": "active",
                "relation_to_prior": "enriches v2",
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
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-003.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
