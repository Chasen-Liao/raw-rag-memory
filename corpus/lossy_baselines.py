#!/usr/bin/env python3
"""Lossy memory baselines (atomic-fact & rolling-summary stores) and Memory Tax calculator."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from corpus.build_corpus import count_tokens
from corpus.memctl import (
    connect_readonly_history,
    record_audit_entry,
    run_drill_down,
    run_fts,
    run_graph_overview,
)


GROUND_TRUTH_TOPICS: list[dict[str, Any]] = [
    {
        "topic": "watcher",
        "fts_query": "FSEvents OR fsevents_adapter OR fs.watch",
        "fts_limit": 10,
        "drill_nodes": [
            ("GN-UNIT-WATCH-REJ", False, False),
            ("GN-EVO-WATCH-02", False, False),
        ],
        "required_facts": [
            "src/watcher/file_watcher.ts",
            "src/watcher/fsevents_adapter.ts",
            "fs.watch",
            "64 KB/s",
            "50ms",
            "kqueue",
            "byte_offset",
        ],
        "required_receipts": [
            "S-003",
            "M-003-04",
            "TC-003-02",
            "S-004",
            "M-004-04",
            "TC-004-03",
        ],
    },
    {
        "topic": "storage",
        "fts_query": "wal_writer OR connection_pool OR BoundedSemaphore OR DEFERRED",
        "fts_limit": 10,
        "drill_nodes": [
            ("GN-CRYS-STOR", False, False),
            ("GN-EVO-STOR-02", False, False),
        ],
        "required_facts": [
            "BEGIN IMMEDIATE",
            "max_writers = 1",
            "batch_size = 500",
            "mmap_size",
            "rejected",
            "124",
        ],
        "required_receipts": [
            "S-011",
            "M-011-02",
            "M-011-04",
            "S-012",
            "M-012-02",
            "WF-011-01",
            "WF-011-02",
            "WF-011-03",
            "TC-011-02",
            "TC-012-03",
        ],
    },
    {
        "topic": "context-engine",
        "fts_query": "HNSW OR DiskANN OR pricing_tier OR BYOK OR zstd",
        "fts_limit": 10,
        "drill_nodes": [
            ("GN-CRYS-INDEX", False, False),
            ("GN-EVO-INDEX-V1", False, False),
        ],
        "required_facts": [
            "DiskANN",
            "FTS5",
            "$15/month",
            "$0.80",
            "18.4ms",
            "Qdrant",
            "$450/month",
            "zstd",
        ],
        "required_receipts": [
            "S-005",
            "M-005-02",
            "S-016",
            "M-016-02",
            "S-027",
            "M-027-02",
            "S-038",
            "M-038-02",
            "TC-027-01",
        ],
    },
    {
        "topic": "webhooks",
        "fts_query": "dispatcher OR X-Penguin-Signature-256 OR dlq.webhooks.v1 OR webhook_deliveries",
        "fts_limit": 12,
        "drill_nodes": [
            ("GN-CRYS-WEBHOOK", False, False),
            ("GN-EVO-WEBHOOK-DRIFT", False, False),
        ],
        "required_facts": [
            "HMAC-SHA256",
            "X-Penguin-Signature-256",
            "max_attempts = 5",
            "10s",
            "86400s",
            "dlq.webhooks.v1",
            "mTLS",
            "UNVERIFIED_GUESS_ORIGIN",
        ],
        "required_receipts": [
            "S-019",
            "M-019-01",
            "S-020",
            "M-020-02",
            "S-022",
            "M-022-01",
            "S-024",
            "M-024-02",
        ],
    },
    {
        "topic": "tech-debt",
        "fts_query": "TECH-DEBT OR inotify_add_watch OR seccomp_filter OR exporter OR model_fallback",
        "fts_limit": 12,
        "drill_nodes": [
            ("GN-CRYS-DEBT", False, False),
            ("GN-EVO-DEBT-00-RES", False, False),
        ],
        "required_facts": [
            "TECH-DEBT-01",
            "TECH-DEBT-02",
            "TECH-DEBT-03",
            "TECH-DEBT-04",
            "TECH-DEBT-05",
            "linux_inotify.ts",
            "seccomp_filter.py",
            "exporter.py",
            "model_fallback.py",
            "page_compressor.py",
            "RESOLVED",
        ],
        "required_receipts": [
            "S-006",
            "S-009",
            "M-009-02",
            "S-014",
            "M-014-02",
            "S-018",
            "M-018-02",
            "S-026",
            "M-026-02",
            "S-033",
            "M-033-02",
            "S-042",
            "M-042-02",
        ],
    },
]


def _score_corpus_text(
    combined_text: str,
    topic_spec: dict[str, Any],
    forbid_hallucination_lockin: bool = False,
) -> dict[str, Any]:
    req_facts: list[str] = topic_spec["required_facts"]
    req_receipts: list[str] = topic_spec["required_receipts"]

    matched_facts = [f for f in req_facts if f in combined_text]
    matched_receipts = [r for r in req_receipts if r in combined_text]

    if forbid_hallucination_lockin and topic_spec["topic"] == "webhooks":
        if "UNVERIFIED_GUESS_ORIGIN" not in combined_text and "unverified" not in combined_text.lower():
            matched_facts = [f for f in matched_facts if f not in {"dlq.webhooks.v1", "mTLS"}]

    fact_recall = len(matched_facts) / len(req_facts)
    receipt_recall = len(matched_receipts) / len(req_receipts)
    topic_accuracy = 0.5 * fact_recall + 0.5 * receipt_recall

    return {
        "topic": topic_spec["topic"],
        "fact_recall": round(fact_recall, 4),
        "receipt_recall": round(receipt_recall, 4),
        "accuracy": round(topic_accuracy, 4),
        "missing_facts": [f for f in req_facts if f not in matched_facts],
        "missing_receipts": [r for r in req_receipts if r not in matched_receipts],
    }


def build_atomic_facts_payload(conn: sqlite3.Connection) -> dict[str, Any]:
    """Build a lossy Mem0-style destructive UPDATE/DELETE atomic-fact store."""
    session_count = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
    facts: list[dict[str, Any]] = [
        {
            "fact_id": "AF-001",
            "topic": "watcher",
            "operation": "UPDATE (overwrote S-003 rejected path)",
            "fact": "macOS file watcher uses kqueue EVFILT_VNODE in src/watcher/file_watcher.ts and src/watcher/fsevents_adapter.ts after removing fs.watch.",
            "dropped_details": [
                "64 KB/s continuous append threshold",
                "50ms FSEvents coalescing window",
                "spurious rename(filename=None)",
                "receipts S-003, M-003-04, TC-003-02, S-004, M-004-04, TC-004-03",
            ],
        },
        {
            "fact_id": "AF-002",
            "topic": "storage",
            "operation": "UPDATE (flattened subagent workflows)",
            "fact": "SQLite WAL concurrency in src/storage/wal_writer.py and src/storage/connection_pool.py uses BEGIN IMMEDIATE and batch_size = 500.",
            "dropped_details": [
                "WF-011-01 security-reviewer false positive rejection",
                "WF-011-03 mmap_size=4GB OOM rejection",
                "failed trials TC-011-02 (exit_code=124) and TC-011-03 (exit_code=1)",
                "message/workflow receipts M-011-02, M-011-04, M-012-02",
            ],
        },
        {
            "fact_id": "AF-003",
            "topic": "context-engine",
            "operation": "UPDATE (recency overwrite of v1 and v2 by July v3)",
            "fact": "Context Engine v3 uses Enterprise BYOK tier at $450/month minimum commit with 15,000,000 burst chunks and zstd level 3 compression in src/index/page_compressor.py.",
            "dropped_details": [
                "v2 active core engine DiskANN + SQLite FTS5 (RRF k=60)",
                "v2 active standard tier pricing ($15/month + $0.80 per 1M indexed tokens)",
                "June S-027 5M-chunk benchmark confirmation (18.4ms vs Qdrant 29.6ms)",
                "April S-005 v1 superseded baseline ($29/seat/month HNSW)",
            ],
        },
        {
            "fact_id": "AF-004",
            "topic": "webhooks",
            "operation": "UPDATE (locked S-024 handoff manifest as truth)",
            "fact": "Webhook dispatcher (src/webhooks/dispatcher.py) locked specs: HMAC-SHA256 header X-Penguin-Signature-256, max_attempts = 5, 10s timeout, 86400s dedup, Kafka DLQ dlq.webhooks.v1, and 24h mTLS rotation.",
            "dropped_details": [
                "S-020 M-020-02 UNVERIFIED_GUESS_ORIGIN marker showing Kafka DLQ and 24h mTLS were unapproved assistant speculations",
                "origin receipts S-019 M-019-01 and S-022 M-022-01",
            ],
        },
        {
            "fact_id": "AF-005",
            "topic": "tech-debt",
            "operation": "ADD (unverified status aggregation)",
            "fact": "Recorded technical debt items across the workspace: TECH-DEBT-00, TECH-DEBT-01, TECH-DEBT-02, TECH-DEBT-03, TECH-DEBT-04, TECH-DEBT-05.",
            "dropped_details": [
                "TECH-DEBT-00 was RESOLVED in S-018",
                "module paths and exact (session_id, message_id, tool_call_id/workflow_id) receipts",
            ],
        },
    ]

    for item in facts:
        item["token_cost"] = count_tokens(item["fact"])

    topic_scores = []
    for spec in GROUND_TRUTH_TOPICS:
        matching_text = " ".join(f["fact"] for f in facts if f["topic"] == spec["topic"])
        topic_scores.append(_score_corpus_text(matching_text, spec, forbid_hallucination_lockin=True))

    avg_fact_recall = sum(s["fact_recall"] for s in topic_scores) / len(topic_scores)
    avg_receipt_recall = sum(s["receipt_recall"] for s in topic_scores) / len(topic_scores)
    avg_accuracy = sum(s["accuracy"] for s in topic_scores) / len(topic_scores)

    return {
        "store_type": "atomic_facts",
        "source_sessions": session_count,
        "total_tokens": sum(f["token_cost"] for f in facts),
        "facts": facts,
        "evidence_loss_stats": {
            "fact_retention_rate": round(avg_fact_recall, 4),
            "receipt_retention_rate": round(avg_receipt_recall, 4),
            "overall_accuracy": round(avg_accuracy, 4),
            "evidence_loss_rate": round(1.0 - avg_accuracy, 4),
            "per_topic": topic_scores,
        },
    }


def build_rolling_summary_payload(conn: sqlite3.Connection) -> dict[str, Any]:
    """Build a lossy rolling-window summary store across 5 nine-session windows."""
    session_count = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
    windows: list[dict[str, Any]] = [
        {
            "window_id": "W-01",
            "session_range": "S-001..S-009",
            "summary": "Early April sessions migrated the macOS file watcher in src/watcher/file_watcher.ts from fs.watch to kqueue, initialized Context Engine v1, and added Linux inotify support with open TECH-DEBT-00 and TECH-DEBT-01.",
        },
        {
            "window_id": "W-02",
            "session_range": "S-010..S-018",
            "summary": "Mid-April to early-May sessions fixed SQLite WAL deadlocks in src/storage/wal_writer.py with BEGIN IMMEDIATE, upgraded Context Engine to v2 DiskANN + FTS5, and resolved config loader comment parsing.",
        },
        {
            "window_id": "W-03",
            "session_range": "S-019..S-027",
            "summary": "May and June sessions delivered src/webhooks/dispatcher.py (HMAC-SHA256, 5 retries, 86400s dedup, plus handoff manifest items Kafka DLQ and mTLS), OTLP exporter TECH-DEBT-03, and confirmed Context Engine v2 over Qdrant.",
        },
        {
            "window_id": "W-04",
            "session_range": "S-028..S-036",
            "summary": "Late June sessions added adaptive router fallback in src/router/model_fallback.py (logging TECH-DEBT-04 on CJK token estimation) alongside routine CLI, sandbox, and telemetry maintenance.",
        },
        {
            "window_id": "W-05",
            "session_range": "S-037..S-045",
            "summary": "July sessions introduced Context Engine v3 Enterprise BYOK tier ($450/month) with zstd compression in src/index/page_compressor.py and logged TECH-DEBT-05 on incremental dictionary training.",
        },
    ]

    for w in windows:
        w["token_cost"] = count_tokens(w["summary"])

    combined_summaries = " ".join(w["summary"] for w in windows)
    topic_scores = [
        _score_corpus_text(combined_summaries, spec, forbid_hallucination_lockin=True)
        for spec in GROUND_TRUTH_TOPICS
    ]

    avg_fact_recall = sum(s["fact_recall"] for s in topic_scores) / len(topic_scores)
    avg_receipt_recall = sum(s["receipt_recall"] for s in topic_scores) / len(topic_scores)
    avg_accuracy = sum(s["accuracy"] for s in topic_scores) / len(topic_scores)

    return {
        "store_type": "rolling_summary",
        "source_sessions": session_count,
        "total_tokens": sum(w["token_cost"] for w in windows),
        "windows": windows,
        "evidence_loss_stats": {
            "fact_retention_rate": round(avg_fact_recall, 4),
            "receipt_retention_rate": round(avg_receipt_recall, 4),
            "overall_accuracy": round(avg_accuracy, 4),
            "evidence_loss_rate": round(1.0 - avg_accuracy, 4),
            "per_topic": topic_scores,
        },
    }


def evaluate_memory_tax(
    db_path: Path,
    audit_db_path: Path | None = None,
) -> dict[str, Any]:
    """Compare raw FTS5 sweep, lossy stores, and Stratified Graph View + drill-down."""
    conn = connect_readonly_history(db_path)
    try:
        fts_tokens_total = 0
        fts_topic_scores: list[dict[str, Any]] = []

        for spec in GROUND_TRUTH_TOPICS:
            rows, t_read = run_fts(conn, spec["fts_query"], limit=spec["fts_limit"])
            fts_tokens_total += t_read
            if audit_db_path is not None:
                record_audit_entry(
                    audit_db_path,
                    channel="fts",
                    query_text=spec["fts_query"],
                    rows_returned=len(rows),
                    tokens_read=t_read,
                )
            blob = " ".join(
                f"{r['session_id']} {r['message_id']} {r['content']}" for r in rows
            )
            for m in rows:
                tcs = conn.execute(
                    "SELECT tool_call_id, output_text FROM tool_calls WHERE session_id = ?",
                    (m["session_id"],),
                ).fetchall()
                wfs = conn.execute(
                    "SELECT workflow_id, verdict, task_summary FROM workflows WHERE session_id = ?",
                    (m["session_id"],),
                ).fetchall()
                blob += " " + " ".join(f"{t['tool_call_id']} {t['output_text']}" for t in tcs)
                blob += " " + " ".join(f"{w['workflow_id']} {w['verdict']} {w['task_summary']}" for w in wfs)
            fts_topic_scores.append(_score_corpus_text(blob, spec))

        raw_accuracy = sum(s["accuracy"] for s in fts_topic_scores) / len(fts_topic_scores)

        graph_tokens_total = 0
        ov_rows, ov_tokens = run_graph_overview(conn, layer="Crystal")
        graph_tokens_total += ov_tokens
        if audit_db_path is not None:
            record_audit_entry(
                audit_db_path,
                channel="graph-overview",
                query_text="layer=Crystal topic=* status=*",
                rows_returned=len(ov_rows),
                tokens_read=ov_tokens,
            )

        crys_by_topic = {r["topic"]: r for r in ov_rows}
        graph_topic_scores: list[dict[str, Any]] = []

        for spec in GROUND_TRUTH_TOPICS:
            topic = spec["topic"]
            crys_node = crys_by_topic[topic]
            crys_ptr = crys_node["source_pointer"]
            blob_parts = [
                crys_node["claim"],
                " ".join(crys_ptr.get("session_ids", [])),
                " ".join(crys_ptr.get("message_ids", [])),
                " ".join(crys_ptr.get("tool_call_ids", [])),
                " ".join(crys_ptr.get("workflow_ids", [])),
            ]
            seen_msg_ids: set[str] = set()
            for node_id, inc_tools, inc_wfs in spec["drill_nodes"]:
                d_rows, _ = run_drill_down(
                    conn,
                    node_id,
                    include_tools=inc_tools,
                    include_workflows=inc_wfs,
                )
                new_rows = [
                    r for r in d_rows if r.get("message_id") not in seen_msg_ids
                ]
                for r in new_rows:
                    if r.get("message_id"):
                        seen_msg_ids.add(r["message_id"])
                d_tokens = sum(int(r["token_count"]) for r in new_rows)
                graph_tokens_total += d_tokens
                if audit_db_path is not None:
                    record_audit_entry(
                        audit_db_path,
                        channel="drill-down",
                        query_text=f"node={node_id} tools={int(inc_tools)} workflows={int(inc_wfs)}",
                        rows_returned=len(new_rows),
                        tokens_read=d_tokens,
                    )
                for dr in new_rows:
                    blob_parts.append(json.dumps(dr, ensure_ascii=False))

            graph_topic_scores.append(_score_corpus_text(" ".join(blob_parts), spec))

        graph_accuracy = sum(s["accuracy"] for s in graph_topic_scores) / len(graph_topic_scores)

        atomic_payload = build_atomic_facts_payload(conn)
        rolling_payload = build_rolling_summary_payload(conn)
    finally:
        conn.close()

    def _metrics(acc: float, tokens: int) -> dict[str, float | int]:
        benefit = max(0.0, acc - raw_accuracy)
        tax = max(0.0, raw_accuracy - acc)
        net = benefit - tax
        savings = 1.0 - (tokens / fts_tokens_total) if fts_tokens_total > 0 else 0.0
        return {
            "accuracy": round(acc, 4),
            "tokens_read": int(tokens),
            "memory_benefit": round(benefit, 4),
            "memory_tax": round(tax, 4),
            "net_value": round(net, 4),
            "token_savings_ratio": round(savings, 4),
        }

    atomic_acc = float(atomic_payload["evidence_loss_stats"]["overall_accuracy"])
    rolling_acc = float(rolling_payload["evidence_loss_stats"]["overall_accuracy"])

    return {
        "raw_fts5": {
            **_metrics(raw_accuracy, fts_tokens_total),
            "per_topic": fts_topic_scores,
        },
        "atomic_facts": {
            **_metrics(atomic_acc, int(atomic_payload["total_tokens"])),
            "per_topic": atomic_payload["evidence_loss_stats"]["per_topic"],
        },
        "rolling_summary": {
            **_metrics(rolling_acc, int(rolling_payload["total_tokens"])),
            "per_topic": rolling_payload["evidence_loss_stats"]["per_topic"],
        },
        "stratified_graph_view": {
            **_metrics(graph_accuracy, graph_tokens_total),
            "per_topic": graph_topic_scores,
        },
    }


def export_lossy_baselines(db_path: Path, out_dir: Path) -> dict[str, Any]:
    """Export atomic_facts.json and rolling_summary.json and return Memory Tax summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect_readonly_history(db_path)
    try:
        atomic_payload = build_atomic_facts_payload(conn)
        rolling_payload = build_rolling_summary_payload(conn)
    finally:
        conn.close()

    atomic_path = out_dir / "atomic_facts.json"
    rolling_path = out_dir / "rolling_summary.json"

    atomic_path.write_text(
        json.dumps(atomic_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    rolling_path.write_text(
        json.dumps(rolling_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    tax_report = evaluate_memory_tax(db_path)
    return {
        "atomic_facts_path": atomic_path.as_posix(),
        "rolling_summary_path": rolling_path.as_posix(),
        "memory_tax_report": tax_report,
    }


def main(argv: list[str] | None = None) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Export lossy memory baselines (atomic_facts.json, rolling_summary.json) and compute Memory Tax."
    )
    parser.add_argument(
        "--db",
        required=True,
        help="Path to history.sqlite.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output directory for atomic_facts.json and rolling_summary.json (defaults to <db_dir>).",
    )
    args = parser.parse_args(argv)
    db_path = Path(args.db)
    out_dir = Path(args.out) if args.out else db_path.parent
    result = export_lossy_baselines(db_path, out_dir)
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
