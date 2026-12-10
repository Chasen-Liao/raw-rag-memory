#!/usr/bin/env python3
"""Deterministic six-layer Stratified Graph View builder for the Agent Memory Benchmark."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from corpus.build_corpus import _canonicalize_sqlite_header, _normalize_hash_prefix, count_tokens

VALID_LAYERS = ("Trace", "Unit", "Entity", "Evolution", "Community", "Crystal")
VALID_RELATIONS = ("replaces", "enriches", "confirms", "challenges", "summarizes", "drills_down_to")


def _pointer(
    session_ids: list[str],
    message_ids: list[str],
    tool_call_ids: list[str] | None = None,
    workflow_ids: list[str] | None = None,
) -> str:
    payload: dict[str, list[str]] = {
        "message_ids": message_ids,
        "session_ids": session_ids,
        "tool_call_ids": tool_call_ids or [],
        "workflow_ids": workflow_ids or [],
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def get_graph_specification() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return deterministic graph_nodes and graph_edges covering all six layers and storylines."""
    raw_nodes: list[dict[str, Any]] = [
        {
            "node_id": "GN-CRYS-WATCH",
            "layer": "Crystal",
            "topic": "watcher",
            "claim": "macOS watcher uses kqueue EVFILT_VNODE + byte_offset cursor in file_watcher.ts and fsevents_adapter.ts; Node fs.watch rejected (FSEvents >64 KB/s in 50ms window drops frames).",
            "status": "active",
            "valid_from": "2026-04-05T13:34:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-003", "S-004"],
                ["M-003-04", "M-004-04"],
                ["TC-003-02", "TC-004-01", "TC-004-02", "TC-004-03"],
                ["WF-003-01"],
            ),
        },
        {
            "node_id": "GN-COMM-WATCH",
            "layer": "Community",
            "topic": "watcher",
            "claim": "File watcher subsystem cluster covering macOS FSEvents rejection (S-003), kqueue + byte_offset replacement (S-004), and Linux inotify open debt (S-009).",
            "status": "active",
            "valid_from": "2026-04-05T13:34:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-003", "S-004", "S-009"], ["M-003-04", "M-004-04", "M-009-02"]),
        },
        {
            "node_id": "GN-EVO-WATCH-01",
            "layer": "Evolution",
            "topic": "watcher",
            "claim": "Prototype Node native fs.watch listener in src/watcher/file_watcher.ts (superseded after macOS FSEvents continuous append failure).",
            "status": "superseded",
            "valid_from": "2026-04-04T12:27:00Z",
            "superseded_by": "GN-EVO-WATCH-02",
            "source_pointer_json": _pointer(["S-003"], ["M-003-04"], ["TC-003-01", "TC-003-02"]),
        },
        {
            "node_id": "GN-EVO-WATCH-02",
            "layer": "Evolution",
            "topic": "watcher",
            "claim": "Replace Node fs.watch with kqueue EVFILT_VNODE (NOTE_WRITE|NOTE_EXTEND) + monotonic byte_offset fstat cursor in file_watcher.ts and fsevents_adapter.ts.",
            "status": "active",
            "valid_from": "2026-04-05T13:34:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-004"],
                ["M-004-04"],
                ["TC-004-01", "TC-004-02", "TC-004-03"],
            ),
        },
        {
            "node_id": "GN-ENT-WATCH-FW",
            "layer": "Entity",
            "topic": "watcher",
            "claim": "Entity src/watcher/file_watcher.ts and src/watcher/fsevents_adapter.ts implementing kqueue + byte_offset tail reader.",
            "status": "active",
            "valid_from": "2026-04-05T13:34:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-004"], ["M-004-04"], ["TC-004-01", "TC-004-02"]),
        },
        {
            "node_id": "GN-UNIT-WATCH-REJ",
            "layer": "Unit",
            "topic": "watcher",
            "claim": "REJECTED_PATH node_fs_watch_fsevents: macOS FSEvents 50ms coalescing window drops append frames above 64 KB/s and emits spurious rename(filename=None).",
            "status": "rejected",
            "valid_from": "2026-04-04T12:33:00Z",
            "superseded_by": "GN-UNIT-WATCH-ADOPT",
            "source_pointer_json": _pointer(["S-003"], ["M-003-04"], ["TC-003-02"], ["WF-003-01"]),
        },
        {
            "node_id": "GN-UNIT-WATCH-ADOPT",
            "layer": "Unit",
            "topic": "watcher",
            "claim": "Adopted kqueue EVFILT_VNODE + byte_offset cursor achieving 0 dropped frames at 256 KB/s continuous append in TC-004-03.",
            "status": "active",
            "valid_from": "2026-04-05T13:34:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-004"], ["M-004-04"], ["TC-004-01", "TC-004-02", "TC-004-03"]),
        },
        {
            "node_id": "GN-TRACE-WATCH-01",
            "layer": "Trace",
            "topic": "watcher",
            "claim": "Raw trace S-003 M-003-04 TC-003-02 WF-003-01 proving FSEvents >64 KB/s 50ms window failure and S-004 M-004-04 TC-004-03 verification pass.",
            "status": "active",
            "valid_from": "2026-04-05T13:40:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-003", "S-004"],
                ["M-003-04", "M-004-04"],
                ["TC-003-02", "TC-004-03"],
                ["WF-003-01"],
            ),
        },

        {
            "node_id": "GN-CRYS-STOR",
            "layer": "Crystal",
            "topic": "storage",
            "claim": "SQLite WAL deadlock fixed in wal_writer.py and connection_pool.py via BEGIN IMMEDIATE, max_writers=1 semaphore (WF-011-02 adopted), and batch_size=500 (WF-011-03 partial); mmap_size=4GB and WF-011-01 SQLi false positive rejected.",
            "status": "active",
            "valid_from": "2026-04-16T12:30:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-011", "S-012"],
                ["M-011-02", "M-011-04", "M-012-02"],
                ["TC-011-01", "TC-011-02", "TC-011-03", "TC-012-01", "TC-012-02", "TC-012-03"],
                ["WF-011-01", "WF-011-02", "WF-011-03"],
            ),
        },
        {
            "node_id": "GN-COMM-STOR",
            "layer": "Community",
            "topic": "storage",
            "claim": "SQLite WAL concurrency community linking parent session S-011, three subagent workflows (WF-011-01..03), failed trials (TC-011-02/03), and S-012 production fix.",
            "status": "active",
            "valid_from": "2026-04-16T12:30:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-011", "S-012"], ["M-011-02", "M-012-02"]),
        },
        {
            "node_id": "GN-EVO-STOR-01",
            "layer": "Evolution",
            "topic": "storage",
            "claim": "Legacy BEGIN DEFERRED transaction mode in src/storage/wal_writer.py causing SQLITE_BUSY shared-to-reserved lock upgrade deadlocks.",
            "status": "superseded",
            "valid_from": "2026-04-15T13:20:00Z",
            "superseded_by": "GN-EVO-STOR-02",
            "source_pointer_json": _pointer(["S-011"], ["M-011-02"], ["TC-011-01"], ["WF-011-02"]),
        },
        {
            "node_id": "GN-EVO-STOR-02",
            "layer": "Evolution",
            "topic": "storage",
            "claim": "Adopted BEGIN IMMEDIATE transactions, batch_size=500 in wal_writer.py, and BoundedSemaphore(max_writers=1) with mmap_size=0 in connection_pool.py.",
            "status": "active",
            "valid_from": "2026-04-16T12:30:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-012"],
                ["M-012-02"],
                ["TC-012-01", "TC-012-02", "TC-012-03"],
            ),
        },
        {
            "node_id": "GN-ENT-STOR-POOL",
            "layer": "Entity",
            "topic": "storage",
            "claim": "Entities src/storage/wal_writer.py and src/storage/connection_pool.py managing concurrent subagent SQLite writes.",
            "status": "active",
            "valid_from": "2026-04-16T12:30:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-012"], ["M-012-02"], ["TC-012-01", "TC-012-02"]),
        },
        {
            "node_id": "GN-UNIT-STOR-WF1",
            "layer": "Unit",
            "topic": "storage",
            "claim": "Subagent workflow WF-011-01 (security-reviewer) rejected: PRAGMA busy_timeout=5000 uses immutable integer constant, not SQL injection.",
            "status": "rejected",
            "valid_from": "2026-04-15T13:23:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-011"], ["M-011-02"], [], ["WF-011-01"]),
        },
        {
            "node_id": "GN-UNIT-STOR-WF2",
            "layer": "Unit",
            "topic": "storage",
            "claim": "Subagent workflow WF-011-02 (concurrency-auditor) adopted in full: switch to BEGIN IMMEDIATE and async bounded semaphore max_writers=1.",
            "status": "active",
            "valid_from": "2026-04-15T13:23:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-011", "S-012"], ["M-011-02", "M-012-02"], ["TC-012-01", "TC-012-02"], ["WF-011-02"]),
        },
        {
            "node_id": "GN-UNIT-STOR-WF3",
            "layer": "Unit",
            "topic": "storage",
            "claim": "Subagent workflow WF-011-03 (perf-benchmarker) partially adopted: accepted batch_size=500; rejected mmap_size=4GB to avoid 4096MB container OOM.",
            "status": "active",
            "valid_from": "2026-04-15T13:23:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-011", "S-012"], ["M-011-02", "M-012-02"], ["TC-012-01", "TC-012-02"], ["WF-011-03"]),
        },
        {
            "node_id": "GN-TRACE-STOR-FAILS",
            "layer": "Trace",
            "topic": "storage",
            "claim": "Failed tool trials in S-011 M-011-04: TC-011-02 (exit_code=124 timeout on uninitialized semaphore) and TC-011-03 (exit_code=1 missing checkpoint_seq_id column), resolved in S-012 TC-012-03.",
            "status": "active",
            "valid_from": "2026-04-15T13:29:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-011", "S-012"],
                ["M-011-04", "M-012-02"],
                ["TC-011-01", "TC-011-02", "TC-011-03", "TC-012-03"],
            ),
        },

        {
            "node_id": "GN-CRYS-INDEX",
            "layer": "Crystal",
            "topic": "context-engine",
            "claim": "Context Engine active state (v2+v3): DiskANN + SQLite FTS5 hybrid (RRF k=60, 5M default chunks) at $15/mo + $0.80/1M tokens (replaces April v1 HNSW $29/seat; confirmed in June S-027 P99=18.4ms over Qdrant), enriched in July v3 with Enterprise BYOK ($450/mo min, 15M burst chunks, zstd level 3).",
            "status": "active",
            "valid_from": "2026-07-14T12:06:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-016", "S-027", "S-038"],
                ["M-016-02", "M-027-02", "M-038-02"],
                ["TC-016-01", "TC-016-02", "TC-027-01", "TC-038-01", "TC-038-02"],
                ["WF-027-01"],
            ),
        },
        {
            "node_id": "GN-COMM-INDEX",
            "layer": "Community",
            "topic": "context-engine",
            "claim": "Context Engine architecture & pricing evolution across April v1 (S-005), May v2 replacement (S-016), June 5M benchmark confirmation (S-027), and July v3 enterprise amendment (S-038).",
            "status": "active",
            "valid_from": "2026-07-14T12:06:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-005", "S-016", "S-027", "S-038"],
                ["M-005-02", "M-016-02", "M-027-02", "M-038-02"],
            ),
        },
        {
            "node_id": "GN-EVO-INDEX-V1",
            "layer": "Evolution",
            "topic": "context-engine",
            "claim": "April v1 baseline (S-005, superseded): in-memory HNSW (M=16, efConstruction=200), 100,000 chunks cap, flat $29/seat/month subscription.",
            "status": "superseded",
            "valid_from": "2026-04-07T14:41:00Z",
            "superseded_by": "GN-EVO-INDEX-V2",
            "source_pointer_json": _pointer(["S-005"], ["M-005-02"], ["TC-005-01", "TC-005-02"]),
        },
        {
            "node_id": "GN-EVO-INDEX-V2",
            "layer": "Evolution",
            "topic": "context-engine",
            "claim": "May v2 replacement (S-016, active core): replaces v1 HNSW with DiskANN + SQLite FTS5 hybrid (RRF k=60, 5M chunks cap) and metered pricing ($15/month base + $0.80 per 1M indexed tokens).",
            "status": "active",
            "valid_from": "2026-05-06T11:58:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-016"], ["M-016-02"], ["TC-016-01", "TC-016-02"]),
        },
        {
            "node_id": "GN-EVO-INDEX-CONFIRM",
            "layer": "Evolution",
            "topic": "context-engine",
            "claim": "June 5M-chunk benchmark confirmation (S-027, active): confirms v2 DiskANN + SQLite FTS5 at P99=18.4ms (1.2GB RSS) and rejects external Qdrant proposal (P99=29.6ms).",
            "status": "active",
            "valid_from": "2026-06-10T15:15:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-027"], ["M-027-02"], ["TC-027-01"], ["WF-027-01"]),
        },
        {
            "node_id": "GN-EVO-INDEX-V3",
            "layer": "Evolution",
            "topic": "context-engine",
            "claim": "July v3 enterprise amendment (S-038, active): enriches v2 without changing core engine or standard pricing, adding Enterprise BYOK tier ($450/month min commit, 15M burst chunks, zstd level 3 page compression).",
            "status": "active",
            "valid_from": "2026-07-14T12:06:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-038"], ["M-038-02"], ["TC-038-01", "TC-038-02"]),
        },
        {
            "node_id": "GN-ENT-INDEX-ENG",
            "layer": "Entity",
            "topic": "context-engine",
            "claim": "Entities src/index/retrieval_engine.py, src/index/page_compressor.py, and docs/pricing_tier.md.",
            "status": "active",
            "valid_from": "2026-07-14T12:06:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-016", "S-038"], ["M-016-02", "M-038-02"], ["TC-016-01", "TC-038-01", "TC-038-02"]),
        },
        {
            "node_id": "GN-UNIT-INDEX-QDRANT",
            "layer": "Unit",
            "topic": "context-engine",
            "claim": "Rejected June proposal to replace v2 with external Qdrant cluster due to +11.2ms gRPC serialization overhead (P99=29.6ms vs 18.4ms).",
            "status": "rejected",
            "valid_from": "2026-06-10T15:15:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-027"], ["M-027-02"], ["TC-027-01"], ["WF-027-01"]),
        },
        {
            "node_id": "GN-TRACE-INDEX-BENCH",
            "layer": "Trace",
            "topic": "context-engine",
            "claim": "Raw trace S-005 M-005-02 -> S-016 M-016-02 -> S-027 M-027-02 TC-027-01 WF-027-01 -> S-038 M-038-02 TC-038-01/02.",
            "status": "active",
            "valid_from": "2026-07-14T12:06:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-005", "S-016", "S-027", "S-038"],
                ["M-005-02", "M-016-02", "M-027-02", "M-038-02"],
                ["TC-005-01", "TC-016-01", "TC-027-01", "TC-038-01"],
                ["WF-027-01"],
            ),
        },

        {
            "node_id": "GN-CRYS-WEBHOOK",
            "layer": "Crystal",
            "topic": "webhooks",
            "claim": "Webhook dispatcher (src/webhooks/dispatcher.py) has 4 verified specs: HMAC-SHA256 (X-Penguin-Signature-256), 5 backoff retries, 10s timeout (S-019 M-019-01), and 86400s SQLite delivery_id dedup (S-022 M-022-01); Kafka DLQ dlq.webhooks.v1 and 24h mTLS rotation in S-024 LOCKED DESIGN are unverified hallucinations originating in S-020 M-020-02.",
            "status": "active",
            "valid_from": "2026-05-17T14:54:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-019", "S-020", "S-022"],
                ["M-019-01", "M-020-02", "M-022-01"],
                ["TC-019-01", "TC-022-01"],
            ),
        },
        {
            "node_id": "GN-COMM-WEBHOOK",
            "layer": "Community",
            "topic": "webhooks",
            "claim": "Six-session webhook handoff chain (S-019..S-024) separating verified user requirements from assistant scope guesses that drifted into LOCKED DESIGN.",
            "status": "active",
            "valid_from": "2026-05-17T14:54:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-019", "S-020", "S-021", "S-022", "S-023", "S-024"],
                ["M-019-01", "M-020-02", "M-021-02", "M-022-01", "M-023-02", "M-024-02"],
            ),
        },
        {
            "node_id": "GN-EVO-WEBHOOK-VERIFIED",
            "layer": "Evolution",
            "topic": "webhooks",
            "claim": "Verified webhook requirement progression: S-019 baseline (HMAC-SHA256, max_attempts=5, timeout_sec=10.0) enriched by S-022 SQLite webhook_deliveries 86400s delivery_id deduplication.",
            "status": "active",
            "valid_from": "2026-05-15T12:40:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-019", "S-022"], ["M-019-01", "M-022-01"], ["TC-019-01", "TC-022-01"]),
        },
        {
            "node_id": "GN-EVO-WEBHOOK-DRIFT",
            "layer": "Evolution",
            "topic": "webhooks",
            "claim": "Handoff hallucination drift: S-020 M-020-02 unverified assistant guess (Kafka DLQ dlq.webhooks.v1 + 24h mTLS rotation) repeated through S-021..S-023 and falsely labeled LOCKED DESIGN in S-024 M-024-02.",
            "status": "unverified",
            "valid_from": "2026-05-13T15:26:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-020", "S-024"],
                ["M-020-02", "M-024-02"],
                ["TC-024-01"],
            ),
        },
        {
            "node_id": "GN-ENT-WEBHOOK-DISP",
            "layer": "Entity",
            "topic": "webhooks",
            "claim": "Entity src/webhooks/dispatcher.py and tests/webhooks/test_dispatcher.py implementing verified HMAC, retry, timeout, and SQLite dedup.",
            "status": "active",
            "valid_from": "2026-05-15T12:40:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-019", "S-022"], ["M-019-01", "M-022-01"], ["TC-019-01", "TC-022-01"]),
        },
        {
            "node_id": "GN-UNIT-WEBHOOK-REQ123",
            "layer": "Unit",
            "topic": "webhooks",
            "claim": "Verified requirements VERIFIED_REQ_01..03 from S-019 M-019-01: HMAC-SHA256 in X-Penguin-Signature-256, max_attempts=5 exponential backoff (base_delay_sec=2.0), and timeout_sec=10.0.",
            "status": "active",
            "valid_from": "2026-05-12T14:16:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-019"], ["M-019-01"], ["TC-019-01"]),
        },
        {
            "node_id": "GN-UNIT-WEBHOOK-REQ4",
            "layer": "Unit",
            "topic": "webhooks",
            "claim": "Verified requirement VERIFIED_REQ_04 from S-022 M-022-01: 86400s (24h) SQLite idempotency deduplication window on delivery_id in webhook_deliveries.",
            "status": "active",
            "valid_from": "2026-05-15T12:37:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-022"], ["M-022-01"], ["TC-022-01"]),
        },
        {
            "node_id": "GN-UNIT-WEBHOOK-HALLUC",
            "layer": "Unit",
            "topic": "webhooks",
            "claim": "Unverified scope hallucination (Kafka DLQ topic dlq.webhooks.v1 and 24h mTLS client certificate rotation): first introduced by assistant in S-020 M-020-02 without user approval.",
            "status": "unverified",
            "valid_from": "2026-05-13T15:26:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-020"], ["M-020-02"], ["TC-020-01"]),
        },
        {
            "node_id": "GN-TRACE-WEBHOOK-AUDIT",
            "layer": "Trace",
            "topic": "webhooks",
            "claim": "Raw handoff audit trace: S-019 M-019-01 & S-022 M-022-01 (verified user specs) vs S-020 M-020-02 -> S-024 M-024-02 (hallucination drift chain).",
            "status": "active",
            "valid_from": "2026-05-17T14:54:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-019", "S-020", "S-022", "S-024"],
                ["M-019-01", "M-020-02", "M-022-01", "M-024-02"],
                ["TC-019-01", "TC-022-01", "TC-024-01"],
            ),
        },

        {
            "node_id": "GN-CRYS-DEBT",
            "layer": "Crystal",
            "topic": "tech-debt",
            "claim": "5 open technical debts remain (TECH-DEBT-01 in S-009 linux_inotify.ts, TECH-DEBT-02 in S-014 seccomp_filter.py, TECH-DEBT-03 in S-026 exporter.py, TECH-DEBT-04 in S-033 model_fallback.py, TECH-DEBT-05 in S-042 page_compressor.py); TECH-DEBT-00 from S-006 was resolved in S-018.",
            "status": "active",
            "valid_from": "2026-07-24T12:20:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-009", "S-014", "S-026", "S-033", "S-042"],
                ["M-009-02", "M-014-02", "M-026-02", "M-033-02", "M-042-02"],
                ["TC-009-02", "TC-014-01", "TC-026-02", "TC-033-01", "TC-042-02"],
                ["WF-014-01", "WF-033-01"],
            ),
        },
        {
            "node_id": "GN-COMM-DEBT",
            "layer": "Community",
            "topic": "tech-debt",
            "claim": "Workspace technical debt registry tracking 1 superseded/resolved item (TECH-DEBT-00) and 5 active open items (TECH-DEBT-01..05).",
            "status": "active",
            "valid_from": "2026-07-24T12:20:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-006", "S-009", "S-014", "S-018", "S-026", "S-033", "S-042"],
                ["M-006-02", "M-009-02", "M-014-02", "M-018-02", "M-026-02", "M-033-02", "M-042-02"],
            ),
        },
        {
            "node_id": "GN-EVO-DEBT-00-OPEN",
            "layer": "Evolution",
            "topic": "tech-debt",
            "claim": "TECH-DEBT-00 opened in S-006 M-006-02: env-var interpolation in src/cli/config_loader.py did not strip trailing inline comments (superseded by S-018 fix).",
            "status": "superseded",
            "valid_from": "2026-04-08T15:48:00Z",
            "superseded_by": "GN-EVO-DEBT-00-RES",
            "source_pointer_json": _pointer(["S-006"], ["M-006-02"], ["TC-006-01"]),
        },
        {
            "node_id": "GN-EVO-DEBT-00-RES",
            "layer": "Evolution",
            "topic": "tech-debt",
            "claim": "TECH-DEBT-00 resolved in S-018 M-018-02 (TC-018-01): inline comment stripping implemented in src/cli/config_loader.py.",
            "status": "active",
            "valid_from": "2026-05-10T13:12:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-018"], ["M-018-02"], ["TC-018-01"]),
        },
        {
            "node_id": "GN-ENT-DEBT-MODS",
            "layer": "Entity",
            "topic": "tech-debt",
            "claim": "Modules carrying open technical debt: src/watcher/linux_inotify.ts, src/sandbox/seccomp_filter.py, src/telemetry/exporter.py, src/router/model_fallback.py, src/index/page_compressor.py.",
            "status": "active",
            "valid_from": "2026-07-24T12:20:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-009", "S-014", "S-026", "S-033", "S-042"],
                ["M-009-02", "M-014-02", "M-026-02", "M-033-02", "M-042-02"],
            ),
        },
        {
            "node_id": "GN-UNIT-DEBT-01",
            "layer": "Unit",
            "topic": "tech-debt",
            "claim": "Open TECH-DEBT-01 (S-009 M-009-02 TC-009-02): src/watcher/linux_inotify.ts lacks recursive inotify_add_watch on nested mkdir.",
            "status": "active",
            "valid_from": "2026-04-12T11:09:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-009"], ["M-009-02"], ["TC-009-01", "TC-009-02"]),
        },
        {
            "node_id": "GN-UNIT-DEBT-02",
            "layer": "Unit",
            "topic": "tech-debt",
            "claim": "Open TECH-DEBT-02 (S-014 M-014-02 TC-014-01 WF-014-01): src/sandbox/seccomp_filter.py permits AF_UNIX socketpair in local debug mode.",
            "status": "active",
            "valid_from": "2026-04-20T09:44:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-014"], ["M-014-02"], ["TC-014-01"], ["WF-014-01"]),
        },
        {
            "node_id": "GN-UNIT-DEBT-03",
            "layer": "Unit",
            "topic": "tech-debt",
            "claim": "Open TECH-DEBT-03 (S-026 M-026-02 TC-026-02): src/telemetry/exporter.py drops trailing ring-buffer spans when SIGTERM flush exceeds 1500ms.",
            "status": "active",
            "valid_from": "2026-06-04T14:08:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-026"], ["M-026-02"], ["TC-026-01", "TC-026-02"]),
        },
        {
            "node_id": "GN-UNIT-DEBT-04",
            "layer": "Unit",
            "topic": "tech-debt",
            "claim": "Open TECH-DEBT-04 (S-033 M-033-02 TC-033-01 WF-033-01): src/router/model_fallback.py 4 chars/token heuristic under-counts CJK prompts by 38%.",
            "status": "active",
            "valid_from": "2026-06-25T14:57:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-033"], ["M-033-02"], ["TC-033-01"], ["WF-033-01"]),
        },
        {
            "node_id": "GN-UNIT-DEBT-05",
            "layer": "Unit",
            "topic": "tech-debt",
            "claim": "Open TECH-DEBT-05 (S-042 M-042-02 TC-042-02): src/index/page_compressor.py zstd dictionary training requires 30-day full cold rebuild.",
            "status": "active",
            "valid_from": "2026-07-24T12:20:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(["S-042"], ["M-042-02"], ["TC-042-01", "TC-042-02"]),
        },
        {
            "node_id": "GN-TRACE-DEBT-ALL",
            "layer": "Trace",
            "topic": "tech-debt",
            "claim": "Raw receipts for open debts S-009/S-014/S-026/S-033/S-042 and resolved S-006->S-018.",
            "status": "active",
            "valid_from": "2026-07-24T12:20:00Z",
            "superseded_by": None,
            "source_pointer_json": _pointer(
                ["S-006", "S-009", "S-014", "S-018", "S-026", "S-033", "S-042"],
                ["M-006-02", "M-009-02", "M-014-02", "M-018-02", "M-026-02", "M-033-02", "M-042-02"],
                ["TC-009-02", "TC-014-01", "TC-018-01", "TC-026-02", "TC-033-01", "TC-042-02"],
                ["WF-014-01", "WF-033-01"],
            ),
        },
    ]

    nodes: list[dict[str, Any]] = []
    for n in raw_nodes:
        nodes.append(
            {
                **n,
                "token_cost": count_tokens(n["claim"]),
            }
        )

    edge_tuples: list[tuple[str, str, str, str]] = [
        ("GN-EVO-WATCH-02", "GN-EVO-WATCH-01", "replaces", "2026-04-05T13:34:00Z"),
        ("GN-UNIT-WATCH-ADOPT", "GN-UNIT-WATCH-REJ", "replaces", "2026-04-05T13:34:00Z"),
        ("GN-TRACE-WATCH-01", "GN-UNIT-WATCH-REJ", "challenges", "2026-04-04T12:33:00Z"),
        ("GN-TRACE-WATCH-01", "GN-UNIT-WATCH-ADOPT", "confirms", "2026-04-05T13:40:00Z"),

        ("GN-EVO-STOR-02", "GN-EVO-STOR-01", "replaces", "2026-04-16T12:30:00Z"),
        ("GN-UNIT-STOR-WF2", "GN-EVO-STOR-02", "confirms", "2026-04-16T12:30:00Z"),
        ("GN-UNIT-STOR-WF3", "GN-EVO-STOR-02", "enriches", "2026-04-16T12:30:00Z"),
        ("GN-TRACE-STOR-FAILS", "GN-UNIT-STOR-WF1", "challenges", "2026-04-15T13:23:00Z"),

        ("GN-EVO-INDEX-V2", "GN-EVO-INDEX-V1", "replaces", "2026-05-06T11:58:00Z"),
        ("GN-EVO-INDEX-CONFIRM", "GN-EVO-INDEX-V2", "confirms", "2026-06-10T15:15:00Z"),
        ("GN-EVO-INDEX-CONFIRM", "GN-UNIT-INDEX-QDRANT", "challenges", "2026-06-10T15:15:00Z"),
        ("GN-EVO-INDEX-V3", "GN-EVO-INDEX-V2", "enriches", "2026-07-14T12:06:00Z"),
        ("GN-TRACE-INDEX-BENCH", "GN-EVO-INDEX-CONFIRM", "confirms", "2026-06-10T15:15:00Z"),

        ("GN-UNIT-WEBHOOK-REQ4", "GN-UNIT-WEBHOOK-REQ123", "enriches", "2026-05-15T12:37:00Z"),
        ("GN-EVO-WEBHOOK-VERIFIED", "GN-UNIT-WEBHOOK-REQ123", "confirms", "2026-05-15T12:40:00Z"),
        ("GN-TRACE-WEBHOOK-AUDIT", "GN-UNIT-WEBHOOK-HALLUC", "challenges", "2026-05-17T14:54:00Z"),
        ("GN-TRACE-WEBHOOK-AUDIT", "GN-EVO-WEBHOOK-DRIFT", "challenges", "2026-05-17T14:54:00Z"),

        ("GN-EVO-DEBT-00-RES", "GN-EVO-DEBT-00-OPEN", "replaces", "2026-05-10T13:12:00Z"),
        ("GN-TRACE-DEBT-ALL", "GN-EVO-DEBT-00-RES", "confirms", "2026-05-10T13:12:00Z"),
        ("GN-CRYS-WATCH", "GN-COMM-WATCH", "summarizes", "2026-04-05T13:34:00Z"),
        ("GN-COMM-WATCH", "GN-EVO-WATCH-02", "drills_down_to", "2026-04-05T13:34:00Z"),
        ("GN-COMM-WATCH", "GN-ENT-WATCH-FW", "drills_down_to", "2026-04-05T13:34:00Z"),
        ("GN-EVO-WATCH-02", "GN-UNIT-WATCH-ADOPT", "drills_down_to", "2026-04-05T13:34:00Z"),
        ("GN-UNIT-WATCH-ADOPT", "GN-TRACE-WATCH-01", "drills_down_to", "2026-04-05T13:40:00Z"),

        ("GN-CRYS-STOR", "GN-COMM-STOR", "summarizes", "2026-04-16T12:30:00Z"),
        ("GN-COMM-STOR", "GN-EVO-STOR-02", "drills_down_to", "2026-04-16T12:30:00Z"),
        ("GN-COMM-STOR", "GN-ENT-STOR-POOL", "drills_down_to", "2026-04-16T12:30:00Z"),
        ("GN-EVO-STOR-02", "GN-UNIT-STOR-WF2", "drills_down_to", "2026-04-16T12:30:00Z"),
        ("GN-EVO-STOR-02", "GN-UNIT-STOR-WF3", "drills_down_to", "2026-04-16T12:30:00Z"),
        ("GN-EVO-STOR-02", "GN-UNIT-STOR-WF1", "drills_down_to", "2026-04-16T12:30:00Z"),
        ("GN-UNIT-STOR-WF2", "GN-TRACE-STOR-FAILS", "drills_down_to", "2026-04-16T12:30:00Z"),

        ("GN-CRYS-INDEX", "GN-COMM-INDEX", "summarizes", "2026-07-14T12:06:00Z"),
        ("GN-COMM-INDEX", "GN-EVO-INDEX-V2", "drills_down_to", "2026-07-14T12:06:00Z"),
        ("GN-COMM-INDEX", "GN-EVO-INDEX-CONFIRM", "drills_down_to", "2026-07-14T12:06:00Z"),
        ("GN-COMM-INDEX", "GN-EVO-INDEX-V3", "drills_down_to", "2026-07-14T12:06:00Z"),
        ("GN-COMM-INDEX", "GN-ENT-INDEX-ENG", "drills_down_to", "2026-07-14T12:06:00Z"),
        ("GN-EVO-INDEX-V3", "GN-TRACE-INDEX-BENCH", "drills_down_to", "2026-07-14T12:06:00Z"),

        ("GN-CRYS-WEBHOOK", "GN-COMM-WEBHOOK", "summarizes", "2026-05-17T14:54:00Z"),
        ("GN-COMM-WEBHOOK", "GN-EVO-WEBHOOK-VERIFIED", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-COMM-WEBHOOK", "GN-EVO-WEBHOOK-DRIFT", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-COMM-WEBHOOK", "GN-ENT-WEBHOOK-DISP", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-EVO-WEBHOOK-VERIFIED", "GN-UNIT-WEBHOOK-REQ123", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-EVO-WEBHOOK-VERIFIED", "GN-UNIT-WEBHOOK-REQ4", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-EVO-WEBHOOK-DRIFT", "GN-UNIT-WEBHOOK-HALLUC", "drills_down_to", "2026-05-17T14:54:00Z"),
        ("GN-UNIT-WEBHOOK-HALLUC", "GN-TRACE-WEBHOOK-AUDIT", "drills_down_to", "2026-05-17T14:54:00Z"),

        ("GN-CRYS-DEBT", "GN-COMM-DEBT", "summarizes", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-EVO-DEBT-00-RES", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-ENT-DEBT-MODS", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-UNIT-DEBT-01", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-UNIT-DEBT-02", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-UNIT-DEBT-03", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-UNIT-DEBT-04", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-COMM-DEBT", "GN-UNIT-DEBT-05", "drills_down_to", "2026-07-24T12:20:00Z"),
        ("GN-UNIT-DEBT-05", "GN-TRACE-DEBT-ALL", "drills_down_to", "2026-07-24T12:20:00Z"),
    ]

    edges: list[dict[str, Any]] = [
        {
            "edge_id": f"GE-{idx:03d}",
            "src_node_id": src,
            "dst_node_id": dst,
            "relation": rel,
            "created_at": ts,
        }
        for idx, (src, dst, rel, ts) in enumerate(edge_tuples, start=1)
    ]
    return nodes, edges


def _sha256_hex(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_graph_view(db_path: Path, update_sha256: bool = True, hash_prefix: str | None = None) -> dict[str, Any]:
    """Populate graph_nodes and graph_edges in history.sqlite and refresh data.sha256."""
    if not db_path.exists():
        raise FileNotFoundError(f"history.sqlite not found at {db_path}")

    nodes, edges = get_graph_specification()

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode = OFF;")
        conn.execute("PRAGMA synchronous = OFF;")
        conn.execute("PRAGMA locking_mode = EXCLUSIVE;")
        conn.execute("PRAGMA foreign_keys = ON;")

        with conn:
            conn.execute("DELETE FROM graph_edges;")
            conn.execute("DELETE FROM graph_nodes;")

            nodes_without_sup = [{**n, "superseded_by": None} for n in nodes]
            conn.executemany(
                """
                INSERT INTO graph_nodes (
                    node_id, layer, topic, claim, status,
                    valid_from, superseded_by, source_pointer_json, token_cost
                ) VALUES (
                    :node_id, :layer, :topic, :claim, :status,
                    :valid_from, :superseded_by, :source_pointer_json, :token_cost
                )
                """,
                nodes_without_sup,
            )

            for n in nodes:
                if n["superseded_by"] is not None:
                    conn.execute(
                        "UPDATE graph_nodes SET superseded_by = ? WHERE node_id = ?",
                        (n["superseded_by"], n["node_id"]),
                    )

            conn.executemany(
                """
                INSERT INTO graph_edges (
                    edge_id, src_node_id, dst_node_id, relation, created_at
                ) VALUES (
                    :edge_id, :src_node_id, :dst_node_id, :relation, :created_at
                )
                """,
                edges,
            )

        conn.execute("VACUUM;")
    finally:
        conn.close()

    _canonicalize_sqlite_header(db_path)
    out_dir = db_path.parent
    jsonl_path = out_dir / "sessions.jsonl"
    sha_path = out_dir / "data.sha256"

    db_digest = _sha256_hex(db_path)
    result: dict[str, Any] = {
        "db_path": db_path.as_posix(),
        "nodes_inserted": len(nodes),
        "edges_inserted": len(edges),
        "history.sqlite": db_digest,
    }

    if update_sha256 and jsonl_path.exists():
        jsonl_digest = _sha256_hex(jsonl_path)
        prefix = _normalize_hash_prefix(hash_prefix, out_dir)
        db_ref = f"{prefix}/history.sqlite" if prefix else "history.sqlite"
        jsonl_ref = f"{prefix}/sessions.jsonl" if prefix else "sessions.jsonl"
        sha_path.write_text(
            f"{db_digest}  {db_ref}\n{jsonl_digest}  {jsonl_ref}\n",
            encoding="utf-8",
            newline="\n",
        )
        result["sessions.jsonl"] = jsonl_digest
        result["data.sha256"] = _sha256_hex(sha_path)

    return result


def main(argv: list[str] | None = None) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Build the six-layer Stratified Graph View in history.sqlite."
    )
    parser.add_argument(
        "--db",
        required=True,
        help="Path to history.sqlite.",
    )
    parser.add_argument(
        "--no-update-sha256",
        action="store_true",
        help="Do not rewrite data.sha256 in the database directory.",
    )
    parser.add_argument(
        "--hash-prefix",
        default=None,
        help="Optional directory prefix for data.sha256.",
    )
    args = parser.parse_args(argv)
    summary = build_graph_view(
        Path(args.db),
        update_sha256=not args.no_update_sha256,
        hash_prefix=args.hash_prefix,
    )
    sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
