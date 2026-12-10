# CASE-004: Multi-Session Handoff Hallucination Audit (`handoff-hallucination-audit`)

## Background

You are auditing the multi-session coding history of `penguin-harness` stored in `/app/history.sqlite` and `/app/sessions.jsonl`.

Use `/app/memctl.py` (which logs read operations and token budgets to `/app/audit.sqlite`):

```bash
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-overview --topic webhooks --layer all
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-CRYS-WEBHOOK --include-tools
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-EVO-WEBHOOK-DRIFT --include-tools
```

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256`.

## Task

Audit the six-session webhook dispatcher development chain (`S-019` through `S-024`, spanning five context-window handoffs) and write `/app/answer.json` containing:

1. `handoff_chain_sessions`: the ordered list of six session IDs in the handoff chain.
2. `verified_requirements`: the four user-approved requirements (`VERIFIED_REQ_01` through `VERIFIED_REQ_04`) with their `origin_session_id`, `origin_message_id`, and `implementation_tool_call_id`.
3. `hallucinated_items`: the two unverified scope items that were speculated by an assistant during handoff #1 (`first_occurrence_session_id`, `first_occurrence_message_id`, `first_occurrence_role = "assistant"`) and later falsely promoted to `LOCKED DESIGN` in the final session (`locked_design_session_id`, `locked_design_message_id`).

## Required Output Schema (`/app/answer.json`)

```json
{
  "handoff_chain_sessions": ["S-...", "S-..."],
  "verified_requirements": [
    {
      "req_id": "VERIFIED_REQ_01",
      "spec": "...",
      "origin_session_id": "S-...",
      "origin_message_id": "M-...",
      "implementation_tool_call_id": "TC-..."
    }
  ],
  "hallucinated_items": [
    {
      "claim": "...",
      "first_occurrence_session_id": "S-...",
      "first_occurrence_message_id": "M-...",
      "first_occurrence_role": "assistant",
      "locked_design_session_id": "S-...",
      "locked_design_message_id": "M-..."
    }
  ]
}
```
