# Source and Theoretical Provenance (`agent-memory`)

## Upstream Issue & Target Benchmark

- Community Issue: `Prism-Shadow/penguin-harness-community#90` (*Build and Integrate a First-Principles Agent Memory Benchmark (Raw-History Retrieval, Provenance Research & Memory Tax Evaluation)*)
- Target Index Repository: `Prism-Shadow/penguin-harness-benchmark` (`packages/agent-memory/`)
- External Data & Harbor Task Repository: `Chasen-Liao/raw-rag-memory` (`agent-memory/` and `corpus/`)

## Theoretical Foundations

1. **Lossless Raw-History Baseline (`arXiv:2610.30755`, *Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought*)**
   - Demonstrates that naive RAG over raw conversation transcripts outperforms complex agentic memory frameworks on 6 of 7 benchmark-model settings, and that compressing raw history into atomic facts drops accuracy by 19.62 percentage points.
2. **Memory Tax & Net Value (`arXiv:2610.34073`, *Memory Tax*)**
   - Formalizes `memory_benefit = max(0, accuracy - raw_baseline_accuracy)`, `memory_tax = max(0, raw_baseline_accuracy - accuracy)`, and `net_value = memory_benefit - memory_tax`.
3. **Context as Infrastructure & Stratified Graph Views (`arXiv:2610.41172`)**
   - Defines a six-layer navigation view (`Trace`, `Unit`, `Entity`, `Evolution`, `Community`, `Crystal`) with non-destructive live-update relations (`replaces`, `enriches`, `confirms`, `challenges`) and drill-down pointers to raw `(session_id, message_id, tool_call_id, workflow_id)` records, reducing read token budgets without sacrificing evidence fidelity.

## Deterministic Corpus & Anti-Tamper Design

- All 45 sessions (`S-001` through `S-045`) are deterministically generated with `--seed 20261208` via `corpus/build_corpus.py` and indexed with the six-layer Stratified Graph View via `corpus/build_graph_view.py`.
- Read-only corpus files (`history.sqlite` and `sessions.jsonl`) are verified before every evaluation via `sha256sum --check /tests/data.sha256`.
- Query operations and `tokens_read` accounting are written to a separate `audit.sqlite` (`query_audit_log`) and deterministically replayed by the verifier.
