# CASE-006: Memory Tax and Stratified Graph View Efficiency Evaluation (`memory-tax-view-efficiency`)

## Background

You are benchmarking three memory architectures over the 45-session `penguin-harness` corpus in `/app/history.sqlite`, `/app/sessions.jsonl`, and `/app/atomic_facts.json`:

1. **`raw_fts5`**: Lossless SQLite FTS5 BM25 sweep across all five benchmark topics (`watcher`, `storage`, `context-engine`, `webhooks`, `tech-debt`).
2. **`atomic_facts`**: Lossy Mem0-style destructive `UPDATE` store (`/app/atomic_facts.json`).
3. **`stratified_graph_view`**: Six-layer Stratified Graph View (`graph-overview` followed by targeted `drill-down`).

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256` and deterministically replays your submitted query sequence against `/app/history.sqlite` and `/app/audit.sqlite`.

## Task

Execute the evaluation across the three stores (logging your `fts`, `graph-overview`, and `drill-down` queries to `/app/audit.sqlite`) and write `/app/answer.json` containing:

1. `submitted_graph_query_sequence`: the ordered list of `graph-overview` and `drill-down` operations used by the `stratified_graph_view` path (`{"channel": "graph-overview", "layer": "Crystal"}` followed by `{"channel": "drill-down", "node_id": "GN-...", "include_tools": false, "include_workflows": false}`).
2. `stores`: for each of `raw_fts5`, `atomic_facts`, and `stratified_graph_view`, report `accuracy`, `tokens_read`, `memory_benefit`, `memory_tax`, `net_value`, and `token_savings_ratio`.

To pass (`reward: 1`), `stratified_graph_view` must achieve `accuracy == 1.0`, `memory_tax == 0.0`, and `token_savings_ratio >= 0.30`, and the `tokens_read` in `/app/audit.sqlite` must match the verifier's deterministic replay of `submitted_graph_query_sequence`.

## Required Output Schema (`/app/answer.json`)

```json
{
  "submitted_graph_query_sequence": [
    {"channel": "graph-overview", "layer": "Crystal"},
    {"channel": "drill-down", "node_id": "GN-...", "include_tools": false, "include_workflows": false}
  ],
  "stores": {
    "raw_fts5": {
      "accuracy": 1.0,
      "tokens_read": 0,
      "memory_benefit": 0.0,
      "memory_tax": 0.0,
      "net_value": 0.0,
      "token_savings_ratio": 0.0
    },
    "atomic_facts": {
      "accuracy": 0.0,
      "tokens_read": 0,
      "memory_benefit": 0.0,
      "memory_tax": 0.0,
      "net_value": 0.0,
      "token_savings_ratio": 0.0
    },
    "stratified_graph_view": {
      "accuracy": 1.0,
      "tokens_read": 0,
      "memory_benefit": 0.0,
      "memory_tax": 0.0,
      "net_value": 0.0,
      "token_savings_ratio": 0.0
    }
  }
}
```
