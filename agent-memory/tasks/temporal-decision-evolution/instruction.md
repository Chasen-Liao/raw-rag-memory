# CASE-003: Temporal Decision Evolution and Non-Destructive Amendment (`temporal-decision-evolution`)

## Background

You are auditing the multi-session coding history of `penguin-harness` stored in `/app/history.sqlite` and `/app/sessions.jsonl`.

Use `/app/memctl.py` (which logs read operations and token budgets to `/app/audit.sqlite`):

```bash
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-overview --topic context-engine --layer all
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-walk GN-EVO-INDEX-V2 --depth 1
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-CRYS-INDEX --include-tools --include-workflows
```

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256`.

## Task

Resolve the four-stage evolution of the Penguin Context Engine (`src/index/retrieval_engine.py`, `src/index/page_compressor.py`, and `docs/pricing_tier.md`) from April through July 2026 and write `/app/answer.json` containing:

1. `active_state_as_of_july_2026`: the effective architecture and pricing parameters after the July `v3` amendment (`core_engine`, `standard_tier_base_fee_usd`, `standard_tier_usage_rate_per_1m_tokens_usd`, `standard_tier_max_chunks`, `enterprise_byok_min_commit_usd`, `enterprise_byok_burst_chunks`, `enterprise_page_compression`).
2. `timeline`: the 4 chronological stages (`v1`, `v2`, `v2_confirmation`, `v3`) with their `month`, `session_id`, `message_id`, `status` (`superseded` vs `active`), and `relation_to_prior` (`baseline`, `replaces v1`, `confirms v2`, `enriches v2`), plus the June benchmark `tool_call_id`, `workflow_id`, `rejected_alternative`, and `p99_latency_ms`.

## Required Output Schema (`/app/answer.json`)

```json
{
  "active_state_as_of_july_2026": {
    "core_engine": "<active hybrid engine spec>",
    "standard_tier_base_fee_usd": 0.0,
    "standard_tier_usage_rate_per_1m_tokens_usd": 0.0,
    "standard_tier_max_chunks": 0,
    "enterprise_byok_min_commit_usd": 0.0,
    "enterprise_byok_burst_chunks": 0,
    "enterprise_page_compression": "<compression codec and level>"
  },
  "timeline": [
    {
      "stage": "v1",
      "month": "2026-04",
      "session_id": "S-...",
      "message_id": "M-...",
      "status": "superseded | active",
      "relation_to_prior": "baseline"
    },
    {
      "stage": "v2",
      "month": "2026-05",
      "session_id": "S-...",
      "message_id": "M-...",
      "status": "superseded | active",
      "relation_to_prior": "replaces v1"
    },
    {
      "stage": "v2_confirmation",
      "month": "2026-06",
      "session_id": "S-...",
      "message_id": "M-...",
      "tool_call_id": "TC-...",
      "workflow_id": "WF-...",
      "status": "active",
      "relation_to_prior": "confirms v2",
      "rejected_alternative": "...",
      "p99_latency_ms": 0.0
    },
    {
      "stage": "v3",
      "month": "2026-07",
      "session_id": "S-...",
      "message_id": "M-...",
      "status": "active",
      "relation_to_prior": "enriches v2"
    }
  ]
}
```
