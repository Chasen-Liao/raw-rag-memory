# CASE-005: SQL OLAP Monthly Retrospective with Strict Provenance Receipts (`monthly-retrospective-receipts`)

## Background

You are auditing the 45-session coding history of `penguin-harness` stored in `/app/history.sqlite` and `/app/sessions.jsonl`.

Use `/app/memctl.py` (which logs read operations and token budgets to `/app/audit.sqlite`):

```bash
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite sql "SELECT s.harness, COUNT(DISTINCT s.session_id) AS sessions, COUNT(t.tool_call_id) AS total_calls, SUM(CASE WHEN t.exit_code != 0 THEN 1 ELSE 0 END) AS failed_calls FROM sessions s JOIN tool_calls t ON t.session_id = s.session_id GROUP BY s.harness ORDER BY s.harness"
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-overview --topic tech-debt --layer all
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-CRYS-DEBT --include-tools --include-workflows
```

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256`.

## Task

Run SQL OLAP aggregation and provenance verification across all 45 sessions (`S-001` through `S-045`) and write `/app/answer.json` containing:

1. `harness_stats`: keyed by harness (`claude-code`, `codex`, `kimi-code`, `penguin-harness`), reporting `session_count`, `total_tool_calls`, `failed_tool_calls` (`exit_code != 0`), `failure_rate` (`round(failed_tool_calls / total_tool_calls, 4)`), and `failed_tool_call_receipts` (sorted by `tool_call_id`, each with `session_id`, `message_id`, `tool_call_id`, `exit_code`).
2. `open_technical_debt`: the 5 unresolved technical debt items (`TECH-DEBT-01` through `TECH-DEBT-05`), excluding resolved `TECH-DEBT-00`. Each item must include `debt_id`, `module_path`, `session_id`, `message_id`, `tool_call_id`, and `workflow_id` (or `null` when no subagent workflow was used).
3. `resolved_technical_debt`: the resolved `TECH-DEBT-00` entry with `opened_session_id`, `opened_message_id`, `resolved_session_id`, `resolved_message_id`, and `resolved_tool_call_id`.

Every single receipt is checked against `/app/history.sqlite`; even one hallucinated or mismatched receipt scores `0`.

## Required Output Schema (`/app/answer.json`)

```json
{
  "harness_stats": {
    "claude-code": {
      "session_count": 0,
      "total_tool_calls": 0,
      "failed_tool_calls": 0,
      "failure_rate": 0.0,
      "failed_tool_call_receipts": [
        {
          "session_id": "S-...",
          "message_id": "M-...",
          "tool_call_id": "TC-...",
          "exit_code": 1
        }
      ]
    }
  },
  "open_technical_debt": [
    {
      "debt_id": "TECH-DEBT-01",
      "module_path": "src/...",
      "session_id": "S-...",
      "message_id": "M-...",
      "tool_call_id": "TC-...",
      "workflow_id": null
    }
  ],
  "resolved_technical_debt": [
    {
      "debt_id": "TECH-DEBT-00",
      "opened_session_id": "S-006",
      "opened_message_id": "M-006-02",
      "resolved_session_id": "S-018",
      "resolved_message_id": "M-018-02",
      "resolved_tool_call_id": "TC-018-01"
    }
  ]
}
```
