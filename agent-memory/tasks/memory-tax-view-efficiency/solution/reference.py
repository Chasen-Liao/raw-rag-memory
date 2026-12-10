#!/usr/bin/env python3
"""Reference solver for CASE-006 (memory-tax-view-efficiency)."""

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
from corpus.lossy_baselines import (
    GROUND_TRUTH_TOPICS,
    evaluate_memory_tax,
    export_lossy_baselines,
)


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
        export_lossy_baselines(app_dir / "history.sqlite", app_dir)
    return app_dir


def solve(app_dir: Path) -> dict[str, Any]:
    db_path = app_dir / "history.sqlite"
    audit_path = app_dir / "audit.sqlite"
    audit_path.unlink(missing_ok=True)

    if not (app_dir / "atomic_facts.json").exists():
        export_lossy_baselines(db_path, app_dir)

    report = evaluate_memory_tax(db_path, audit_db_path=audit_path)

    query_seq: list[dict[str, Any]] = [
        {"channel": "graph-overview", "layer": "Crystal"}
    ]
    for spec in GROUND_TRUTH_TOPICS:
        for node_id, inc_tools, inc_wfs in spec["drill_nodes"]:
            query_seq.append(
                {
                    "channel": "drill-down",
                    "node_id": node_id,
                    "include_tools": bool(inc_tools),
                    "include_workflows": bool(inc_wfs),
                }
            )

    def _strip_per_topic(entry: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in entry.items() if k != "per_topic"}

    answer: dict[str, Any] = {
        "submitted_graph_query_sequence": query_seq,
        "stores": {
            "raw_fts5": _strip_per_topic(report["raw_fts5"]),
            "atomic_facts": _strip_per_topic(report["atomic_facts"]),
            "stratified_graph_view": _strip_per_topic(report["stratified_graph_view"]),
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
    parser = argparse.ArgumentParser(description="Run reference solver for CASE-006.")
    parser.add_argument("--app-dir", default=None, help="Override /app workspace directory.")
    args = parser.parse_args(argv)
    app_dir = resolve_app_dir(args.app_dir)
    solve(app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
