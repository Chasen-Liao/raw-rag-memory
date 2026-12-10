#!/usr/bin/env python3
"""Lossless raw-history baseline CLI with isolated audit.sqlite token accounting."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.request import pathname2url

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from corpus.build_corpus import count_tokens


DENIED_SQLITE_ACTIONS = {
    sqlite3.SQLITE_INSERT,
    sqlite3.SQLITE_UPDATE,
    sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX,
    sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX,
    sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_ALTER_TABLE,
    sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_REINDEX,
    sqlite3.SQLITE_ANALYZE,
}

FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[一-鿿]+")


def _read_only_authorizer(
    action: int,
    arg1: str | None,
    _arg2: str | None,
    _dbname: str | None,
    _source: str | None,
) -> int:
    del _arg2, _dbname, _source
    if action in DENIED_SQLITE_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        pragma_name = (arg1 or "").lower()
        if pragma_name in {
            "data_version",
            "table_info",
            "index_list",
            "index_info",
            "foreign_key_list",
            "quick_check",
            "integrity_check",
        }:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def connect_readonly_history(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(f"History database not found: {db_path}")
    resolved = db_path.resolve()
    uri = f"file:{pathname2url(str(resolved))}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.set_authorizer(_read_only_authorizer)
    return conn


_AUDIT_SCHEMA_CACHE: str | None = None


def _load_audit_schema_sql() -> str:
    global _AUDIT_SCHEMA_CACHE
    if _AUDIT_SCHEMA_CACHE is None:
        schema_path = Path(__file__).resolve().parent / "schema.sql"
        raw_sql = schema_path.read_text(encoding="utf-8")
        parts = raw_sql.split("-- AUDIT_SCHEMA_SPLIT")
        _AUDIT_SCHEMA_CACHE = parts[1] if len(parts) > 1 else raw_sql
    return _AUDIT_SCHEMA_CACHE


def record_audit_entry(
    audit_db_path: Path,
    channel: str,
    query_text: str,
    rows_returned: int,
    tokens_read: int,
) -> int:
    audit_db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(audit_db_path))
    try:
        conn.execute("PRAGMA synchronous = OFF;")
        conn.execute("PRAGMA journal_mode = MEMORY;")
        conn.executescript(_load_audit_schema_sql())
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with conn:
            cur = conn.execute(
                """
                INSERT INTO query_audit_log (
                    timestamp, channel, query_text, rows_returned, tokens_read
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (now_iso, channel, query_text, int(rows_returned), int(tokens_read)),
            )
            return int(cur.lastrowid or 0)
    finally:
        conn.close()


def _sanitize_fts_query(raw_query: str) -> str:
    tokens = FTS_TOKEN_RE.findall(raw_query)
    if not tokens:
        raise ValueError(f"Empty FTS5 query: {raw_query!r}")
    parts: list[str] = []
    for tok in tokens:
        upper = tok.upper()
        if upper in {"AND", "OR", "NOT"} and parts:
            parts.append(upper)
        else:
            parts.append(f'"{tok}"')
    while parts and parts[-1] in {"AND", "OR", "NOT"}:
        parts.pop()
    return " ".join(parts)


def run_fts(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 10,
    session_id: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    fts_expr = _sanitize_fts_query(query)
    params: list[Any] = [fts_expr]
    session_clause = ""
    if session_id:
        session_clause = "AND m.session_id = ?"
        params.append(session_id)
    params.append(limit)

    sql = f"""
        SELECT
            m.message_id,
            m.session_id,
            m.turn_index,
            m.role,
            m.created_at,
            m.content,
            m.token_count,
            ROUND(bm25(messages_fts), 6) AS bm25_score
        FROM messages_fts
        JOIN messages m ON m.message_id = messages_fts.message_id
        WHERE messages_fts MATCH ?
          AND m.is_active = 1
          {session_clause}
        ORDER BY bm25(messages_fts) ASC, m.message_id ASC
        LIMIT ?
    """
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    tokens_read = sum(int(r["token_count"]) for r in rows)
    return rows, tokens_read


def run_grep(
    conn: sqlite3.Connection,
    pattern: str,
    limit: int = 20,
    target: str = "messages",
    ignore_case: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    flags = re.IGNORECASE if ignore_case else 0
    regex = re.compile(pattern, flags)
    results: list[dict[str, Any]] = []
    tokens_read = 0

    if target in {"messages", "all"}:
        cur = conn.execute(
            """
            SELECT message_id, session_id, turn_index, role, created_at, content, token_count
            FROM messages
            WHERE is_active = 1
            ORDER BY session_id ASC, turn_index ASC
            """
        )
        for r in cur:
            if regex.search(r["content"]):
                item = dict(r)
                item["source_table"] = "messages"
                results.append(item)
                tokens_read += int(r["token_count"])
                if len(results) >= limit:
                    return results, tokens_read

    if target in {"tools", "all"} and len(results) < limit:
        cur = conn.execute(
            """
            SELECT tool_call_id, session_id, message_id, tool_name, target_path, exit_code, input_json, output_text
            FROM tool_calls
            ORDER BY tool_call_id ASC
            """
        )
        for r in cur:
            blob = f"{r['target_path'] or ''} {r['input_json']} {r['output_text']}"
            if regex.search(blob):
                item = dict(r)
                t_cost = count_tokens(blob)
                item["token_count"] = t_cost
                item["source_table"] = "tool_calls"
                results.append(item)
                tokens_read += t_cost
                if len(results) >= limit:
                    return results, tokens_read

    if target in {"workflows", "all"} and len(results) < limit:
        cur = conn.execute(
            """
            SELECT workflow_id, session_id, agent_type, task_summary, verdict, transcript_json
            FROM workflows
            ORDER BY workflow_id ASC
            """
        )
        for r in cur:
            blob = f"{r['task_summary']} {r['transcript_json']}"
            if regex.search(blob):
                item = dict(r)
                t_cost = count_tokens(blob)
                item["token_count"] = t_cost
                item["source_table"] = "workflows"
                results.append(item)
                tokens_read += t_cost
                if len(results) >= limit:
                    return results, tokens_read

    return results, tokens_read


def run_show_session(
    conn: sqlite3.Connection,
    session_id: str,
    include_tools: bool = False,
    include_workflows: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    s_row = conn.execute(
        "SELECT * FROM sessions WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if s_row is None:
        return [], 0

    m_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT message_id, session_id, turn_index, role, created_at, content, token_count
            FROM messages
            WHERE session_id = ? AND is_active = 1
            ORDER BY turn_index ASC
            """,
            (session_id,),
        ).fetchall()
    ]
    tokens_read = sum(int(m["token_count"]) for m in m_rows)
    payload: dict[str, Any] = {
        **dict(s_row),
        "messages": m_rows,
    }

    if include_tools:
        tc_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT tool_call_id, session_id, message_id, tool_name, target_path, exit_code, input_json, output_text
                FROM tool_calls
                WHERE session_id = ?
                ORDER BY tool_call_id ASC
                """,
                (session_id,),
            ).fetchall()
        ]
        for tc in tc_rows:
            tokens_read += count_tokens(f"{tc['input_json']} {tc['output_text']}")
        payload["tool_calls"] = tc_rows

    if include_workflows:
        wf_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT workflow_id, session_id, agent_type, task_summary, verdict, transcript_json
                FROM workflows
                WHERE session_id = ?
                ORDER BY workflow_id ASC
                """,
                (session_id,),
            ).fetchall()
        ]
        for wf in wf_rows:
            tokens_read += count_tokens(f"{wf['task_summary']} {wf['transcript_json']}")
        payload["workflows"] = wf_rows

    return [payload], tokens_read


def run_show_message(
    conn: sqlite3.Connection,
    message_id: str,
    context: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    target = conn.execute(
        """
        SELECT message_id, session_id, turn_index, role, created_at, content, token_count
        FROM messages
        WHERE message_id = ? AND is_active = 1
        """,
        (message_id,),
    ).fetchone()
    if target is None:
        return [], 0

    if context <= 0:
        rows = [dict(target)]
    else:
        lo = max(1, int(target["turn_index"]) - context)
        hi = int(target["turn_index"]) + context
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT message_id, session_id, turn_index, role, created_at, content, token_count
                FROM messages
                WHERE session_id = ? AND is_active = 1 AND turn_index BETWEEN ? AND ?
                ORDER BY turn_index ASC
                """,
                (target["session_id"], lo, hi),
            ).fetchall()
        ]
    tokens_read = sum(int(r["token_count"]) for r in rows)
    return rows, tokens_read


def run_sql(
    conn: sqlite3.Connection,
    sql_query: str,
) -> tuple[list[dict[str, Any]], int]:
    stripped = sql_query.strip()
    if not stripped:
        raise ValueError("Empty SQL query")
    cur = conn.execute(stripped)
    rows = [dict(r) for r in cur.fetchall()]
    tokens_read = 0
    for r in rows:
        if "token_count" in r and "content" in r and isinstance(r["token_count"], int):
            row_tokens = int(r["token_count"])
        else:
            val_tokens = sum(count_tokens(str(v)) for v in r.values() if v is not None)
            row_tokens = max(4, val_tokens)
        tokens_read += row_tokens
    return rows, tokens_read


def _hydrate_graph_node(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["source_pointer"] = json.loads(item["source_pointer_json"])
    return item


def run_graph_overview(
    conn: sqlite3.Connection,
    topic: str | None = None,
    layer: str = "Crystal",
    status: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if topic:
        clauses.append("topic = ?")
        params.append(topic)
    if layer and layer.lower() != "all":
        clauses.append("layer = ?")
        params.append(layer)
    if status and status.lower() != "all":
        clauses.append("status = ?")
        params.append(status)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT
            node_id, layer, topic, claim, status,
            valid_from, superseded_by, source_pointer_json, token_cost
        FROM graph_nodes
        {where_sql}
        ORDER BY topic ASC, node_id ASC
    """
    rows = [_hydrate_graph_node(r) for r in conn.execute(sql, params).fetchall()]
    tokens_read = sum(int(r["token_cost"]) for r in rows)
    return rows, tokens_read


def run_graph_walk(
    conn: sqlite3.Connection,
    node_id: str,
    relation: str | None = None,
    direction: str = "both",
    depth: int = 1,
) -> tuple[list[dict[str, Any]], int]:
    root_row = conn.execute(
        """
        SELECT node_id, layer, topic, claim, status, valid_from, superseded_by, source_pointer_json, token_cost
        FROM graph_nodes
        WHERE node_id = ?
        """,
        (node_id,),
    ).fetchone()
    if root_row is None:
        return [], 0

    max_hops = max(1, min(int(depth), 6))
    visited_nodes: dict[str, dict[str, Any]] = {}
    root_item = _hydrate_graph_node(root_row)
    root_item["hop"] = 0
    root_item["edges"] = []
    visited_nodes[node_id] = root_item

    frontier = [node_id]
    seen_edges: set[str] = set()

    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        next_frontier: list[str] = []
        for curr_id in frontier:
            edge_rows: list[sqlite3.Row] = []
            if direction in {"out", "both"}:
                if relation:
                    edge_rows.extend(
                        conn.execute(
                            "SELECT * FROM graph_edges WHERE src_node_id = ? AND relation = ? ORDER BY edge_id ASC",
                            (curr_id, relation),
                        ).fetchall()
                    )
                else:
                    edge_rows.extend(
                        conn.execute(
                            "SELECT * FROM graph_edges WHERE src_node_id = ? ORDER BY edge_id ASC",
                            (curr_id,),
                        ).fetchall()
                    )
            if direction in {"in", "both"}:
                if relation:
                    edge_rows.extend(
                        conn.execute(
                            "SELECT * FROM graph_edges WHERE dst_node_id = ? AND relation = ? ORDER BY edge_id ASC",
                            (curr_id, relation),
                        ).fetchall()
                    )
                else:
                    edge_rows.extend(
                        conn.execute(
                            "SELECT * FROM graph_edges WHERE dst_node_id = ? ORDER BY edge_id ASC",
                            (curr_id,),
                        ).fetchall()
                    )

            for er in edge_rows:
                edge_dict = dict(er)
                eid = edge_dict["edge_id"]
                if eid not in seen_edges:
                    seen_edges.add(eid)
                    visited_nodes[curr_id]["edges"].append(edge_dict)

                neighbor_id = (
                    edge_dict["dst_node_id"]
                    if edge_dict["src_node_id"] == curr_id
                    else edge_dict["src_node_id"]
                )
                if neighbor_id not in visited_nodes:
                    nrow = conn.execute(
                        """
                        SELECT node_id, layer, topic, claim, status, valid_from, superseded_by, source_pointer_json, token_cost
                        FROM graph_nodes
                        WHERE node_id = ?
                        """,
                        (neighbor_id,),
                    ).fetchone()
                    if nrow is not None:
                        nitem = _hydrate_graph_node(nrow)
                        nitem["hop"] = hop
                        nitem["edges"] = [edge_dict]
                        visited_nodes[neighbor_id] = nitem
                        next_frontier.append(neighbor_id)
        frontier = next_frontier

    rows = list(visited_nodes.values())
    tokens_read = sum(int(r["token_cost"]) for r in rows)
    return rows, tokens_read


def run_drill_down(
    conn: sqlite3.Connection,
    node_id: str,
    include_tools: bool = False,
    include_workflows: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    node_row = conn.execute(
        "SELECT node_id, topic, layer, status, source_pointer_json FROM graph_nodes WHERE node_id = ?",
        (node_id,),
    ).fetchone()
    if node_row is None:
        return [], 0

    pointer = json.loads(node_row["source_pointer_json"])
    msg_ids: list[str] = pointer.get("message_ids", [])
    tc_ids: list[str] = pointer.get("tool_call_ids", [])
    wf_ids: list[str] = pointer.get("workflow_ids", [])

    results: list[dict[str, Any]] = []
    tokens_read = 0

    if msg_ids:
        placeholders = ",".join("?" for _ in msg_ids)
        m_rows = conn.execute(
            f"""
            SELECT message_id, session_id, turn_index, role, created_at, content, token_count
            FROM messages
            WHERE message_id IN ({placeholders}) AND is_active = 1
            ORDER BY session_id ASC, turn_index ASC
            """,
            msg_ids,
        ).fetchall()
        for mr in m_rows:
            item = dict(mr)
            item["node_id"] = node_id
            item["evidence_type"] = "message"
            results.append(item)
            tokens_read += int(item["token_count"])

    if include_tools and tc_ids:
        placeholders = ",".join("?" for _ in tc_ids)
        tc_rows = conn.execute(
            f"""
            SELECT tool_call_id, session_id, message_id, tool_name, target_path, exit_code, input_json, output_text
            FROM tool_calls
            WHERE tool_call_id IN ({placeholders})
            ORDER BY tool_call_id ASC
            """,
            tc_ids,
        ).fetchall()
        for tr in tc_rows:
            item = dict(tr)
            t_cost = count_tokens(f"{item['input_json']} {item['output_text']}")
            item["token_count"] = t_cost
            item["node_id"] = node_id
            item["evidence_type"] = "tool_call"
            results.append(item)
            tokens_read += t_cost

    if include_workflows and wf_ids:
        placeholders = ",".join("?" for _ in wf_ids)
        wf_rows = conn.execute(
            f"""
            SELECT workflow_id, session_id, agent_type, task_summary, verdict, transcript_json
            FROM workflows
            WHERE workflow_id IN ({placeholders})
            ORDER BY workflow_id ASC
            """,
            wf_ids,
        ).fetchall()
        for wr in wf_rows:
            item = dict(wr)
            t_cost = count_tokens(f"{item['task_summary']} {item['transcript_json']}")
            item["token_count"] = t_cost
            item["node_id"] = node_id
            item["evidence_type"] = "workflow"
            results.append(item)
            tokens_read += t_cost

    return results, tokens_read


def main(argv: list[str] | None = None) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Query the lossless raw-history corpus with automatic audit.sqlite token accounting."
    )
    parser.add_argument(
        "--db",
        required=True,
        help="Path to read-only history.sqlite.",
    )
    parser.add_argument(
        "--audit-db",
        default=None,
        help="Path to writable audit.sqlite (defaults to <db_dir>/audit.sqlite).",
    )

    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    p_fts = subparsers.add_parser("fts", help="BM25 full-text search over messages_fts.")
    p_fts.add_argument("query", help="FTS5 search query terms.")
    p_fts.add_argument("--limit", type=int, default=10, help="Max rows to return (default: 10).")
    p_fts.add_argument("--session", default=None, help="Optional session_id filter.")

    p_grep = subparsers.add_parser("grep", help="Deterministic regex search over raw transcripts.")
    p_grep.add_argument("pattern", help="Regular expression pattern.")
    p_grep.add_argument("--limit", type=int, default=20, help="Max rows to return (default: 20).")
    p_grep.add_argument(
        "--target",
        choices=("messages", "tools", "workflows", "all"),
        default="messages",
        help="Target table(s) to scan.",
    )
    p_grep.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive regex match.")

    p_sql = subparsers.add_parser("sql", help="Execute a read-only SQL SELECT query.")
    p_sql.add_argument("query", help="Read-only SQL SELECT statement.")

    p_sess = subparsers.add_parser("show-session", help="Show a full session transcript.")
    p_sess.add_argument("session_id", help="Session ID (e.g. S-003).")
    p_sess.add_argument("--include-tools", action="store_true", help="Include tool_calls for the session.")
    p_sess.add_argument("--include-workflows", action="store_true", help="Include subagent workflows for the session.")

    p_msg = subparsers.add_parser("show-message", help="Show a single message and optional turn context.")
    p_msg.add_argument("message_id", help="Message ID (e.g. M-003-04).")
    p_msg.add_argument("--context", type=int, default=0, help="Surrounding turns before and after.")

    p_gov = subparsers.add_parser("graph-overview", help="List Stratified Graph View nodes by layer/topic.")
    p_gov.add_argument("--topic", default=None, help="Filter by topic (watcher, storage, context-engine, webhooks, tech-debt).")
    p_gov.add_argument("--layer", default="Crystal", help="Graph layer (Crystal, Community, Evolution, Entity, Unit, Trace, or all).")
    p_gov.add_argument("--status", default=None, help="Optional status filter (active, superseded, rejected, unverified, or all).")

    p_gwalk = subparsers.add_parser("graph-walk", help="Traverse live-update and hierarchy edges from a graph node.")
    p_gwalk.add_argument("node_id", help="Starting graph node_id (e.g. GN-EVO-INDEX-V2).")
    p_gwalk.add_argument("--relation", default=None, help="Optional relation filter (replaces, enriches, confirms, challenges, summarizes, drills_down_to).")
    p_gwalk.add_argument("--direction", choices=("out", "in", "both"), default="both", help="Edge traversal direction.")
    p_gwalk.add_argument("--depth", type=int, default=1, help="Max traversal hops (1..6).")

    p_drill = subparsers.add_parser("drill-down", help="Resolve a graph node's source_pointer_json to raw messages/tools/workflows.")
    p_drill.add_argument("node_id", help="Target graph node_id (e.g. GN-CRYS-WATCH or GN-UNIT-WATCH-REJ).")
    p_drill.add_argument("--include-tools", action="store_true", help="Also resolve pointed tool_call_ids.")
    p_drill.add_argument("--include-workflows", action="store_true", help="Also resolve pointed workflow_ids.")

    args = parser.parse_args(argv)
    db_path = Path(args.db)
    audit_path = Path(args.audit_db) if args.audit_db else (db_path.parent / "audit.sqlite")

    conn = connect_readonly_history(db_path)
    try:
        if args.subcommand == "fts":
            rows, tokens_read = run_fts(conn, args.query, limit=args.limit, session_id=args.session)
            query_text = args.query
        elif args.subcommand == "grep":
            rows, tokens_read = run_grep(
                conn,
                args.pattern,
                limit=args.limit,
                target=args.target,
                ignore_case=args.ignore_case,
            )
            query_text = f"target={args.target} pattern={args.pattern}"
        elif args.subcommand == "sql":
            rows, tokens_read = run_sql(conn, args.query)
            query_text = args.query
        elif args.subcommand == "show-session":
            rows, tokens_read = run_show_session(
                conn,
                args.session_id,
                include_tools=args.include_tools,
                include_workflows=args.include_workflows,
            )
            query_text = args.session_id
        elif args.subcommand == "show-message":
            rows, tokens_read = run_show_message(conn, args.message_id, context=args.context)
            query_text = f"{args.message_id} (context={args.context})"
        elif args.subcommand == "graph-overview":
            rows, tokens_read = run_graph_overview(
                conn,
                topic=args.topic,
                layer=args.layer,
                status=args.status,
            )
            query_text = f"layer={args.layer} topic={args.topic or '*'} status={args.status or '*'}"
        elif args.subcommand == "graph-walk":
            rows, tokens_read = run_graph_walk(
                conn,
                args.node_id,
                relation=args.relation,
                direction=args.direction,
                depth=args.depth,
            )
            query_text = f"node={args.node_id} relation={args.relation or '*'} dir={args.direction} depth={args.depth}"
        elif args.subcommand == "drill-down":
            rows, tokens_read = run_drill_down(
                conn,
                args.node_id,
                include_tools=args.include_tools,
                include_workflows=args.include_workflows,
            )
            query_text = (
                f"node={args.node_id} tools={int(args.include_tools)} workflows={int(args.include_workflows)}"
            )
        else:
            raise ValueError(f"Unsupported subcommand: {args.subcommand}")
    finally:
        conn.close()

    query_id = record_audit_entry(
        audit_db_path=audit_path,
        channel=args.subcommand,
        query_text=query_text,
        rows_returned=len(rows),
        tokens_read=tokens_read,
    )

    output = {
        "channel": args.subcommand,
        "query": query_text,
        "query_id": query_id,
        "rows_returned": len(rows),
        "tokens_read": tokens_read,
        "results": rows,
    }
    sys.stdout.write(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
