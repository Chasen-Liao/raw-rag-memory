-- Schema for the First-Principles Agent Memory Benchmark (issue #90)
-- Part 1: history.sqlite (read-only during evaluation, verified by data.sha256)

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    harness TEXT NOT NULL,
    project TEXT NOT NULL,
    git_branch TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    parent_session_id TEXT REFERENCES sessions(session_id)
);

CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    turn_index INTEGER NOT NULL,
    role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS tool_calls (
    tool_call_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    message_id TEXT NOT NULL REFERENCES messages(message_id),
    tool_name TEXT NOT NULL,
    target_path TEXT,
    exit_code INTEGER NOT NULL,
    input_json TEXT NOT NULL,
    output_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    agent_type TEXT NOT NULL,
    task_summary TEXT NOT NULL,
    verdict TEXT NOT NULL,
    transcript_json TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    message_id UNINDEXED,
    session_id UNINDEXED,
    content,
    tokenize = 'porter unicode61'
);

CREATE TABLE IF NOT EXISTS graph_nodes (
    node_id TEXT PRIMARY KEY,
    layer TEXT NOT NULL,
    topic TEXT NOT NULL,
    claim TEXT NOT NULL,
    status TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    superseded_by TEXT REFERENCES graph_nodes(node_id),
    source_pointer_json TEXT NOT NULL,
    token_cost INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS graph_edges (
    edge_id TEXT PRIMARY KEY,
    src_node_id TEXT NOT NULL REFERENCES graph_nodes(node_id),
    dst_node_id TEXT NOT NULL REFERENCES graph_nodes(node_id),
    relation TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_session_turn ON messages(session_id, turn_index);
CREATE INDEX IF NOT EXISTS idx_tool_calls_session ON tool_calls(session_id);
CREATE INDEX IF NOT EXISTS idx_tool_calls_message ON tool_calls(message_id);
CREATE INDEX IF NOT EXISTS idx_workflows_session ON workflows(session_id);
CREATE INDEX IF NOT EXISTS idx_graph_nodes_topic_layer ON graph_nodes(topic, layer);
CREATE INDEX IF NOT EXISTS idx_graph_edges_src ON graph_edges(src_node_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_dst ON graph_edges(dst_node_id);

-- AUDIT_SCHEMA_SPLIT
-- Part 2: audit.sqlite (separate writable file, replayed deterministically by the verifier)

CREATE TABLE IF NOT EXISTS query_audit_log (
    query_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    channel TEXT NOT NULL,
    query_text TEXT NOT NULL,
    rows_returned INTEGER NOT NULL,
    tokens_read INTEGER NOT NULL
);
