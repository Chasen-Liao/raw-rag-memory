# First-Principles Agent Memory Benchmark (`agent-memory`)

Harbor 0.23.0 task suite for evaluating agent memory systems against a lossless raw-history baseline (`SQLite FTS5 + BM25`) and a six-layer Stratified Graph View with raw drill-down pointers.

## Task Catalogue (6-Case MVP)

| Case ID | Task Directory | Core Capability Evaluated |
| --- | --- | --- |
| `CASE-001` | `tasks/provenance-rejected-path` | Rejected path rationale (`fs.watch`), quantitative macOS `FSEvents` failure boundary (`>64 KB/s` in `50ms` window), and exact tool/workflow provenance receipts |
| `CASE-002` | `tasks/subagent-workflow-trace` | Multi-hop SQLite WAL deadlock fix across parent session `S-011`, three review subagent workflows (`adopted`, `rejected`, `partially_adopted`), and failed tool trials |
| `CASE-003` | `tasks/temporal-decision-evolution` | Four-stage architecture and pricing state across April (`v1`), May (`v2` replacement), June (benchmark confirmation), and July (`v3` enterprise BYOK amendment enriching `v2`) |
| `CASE-004` | `tasks/handoff-hallucination-audit` | Auditing 5 sequential context-window handoffs (`S-019..S-024`) to separate verified user specs from unverified assistant scope guesses promoted to `LOCKED DESIGN` |
| `CASE-005` | `tasks/monthly-retrospective-receipts` | SQL OLAP aggregation across 45 sessions for per-harness tool failure rates and open vs resolved technical debt with mandatory `(session_id, message_id, tool_call_id/workflow_id)` receipts |
| `CASE-006` | `tasks/memory-tax-view-efficiency` | Deterministic replay of query sequences across Raw FTS5, Lossy Atomic Facts, and Stratified Graph View to measure `memory_benefit`, `memory_tax`, `net_value`, and `token_savings_ratio` |

## Running Locally

```bash
# Run reference solver and verifier for a single task
python3 agent-memory/tasks/provenance-rejected-path/solution/reference.py
bash agent-memory/tasks/provenance-rejected-path/tests/test.sh

# Run full pytest suite across corpus, graph view, and all 6 task verifiers
pytest --import-mode=importlib tests/ agent-memory/tasks/*/tests/evaluate.py
```

## Running with Harbor 0.23.0

```bash
cd agent-memory
harbor run -p tasks/provenance-rejected-path -a penguin-agent -m <provider/model> --timeout 1200
```
