# CASE-002: Subagent Workflow Trace and Partial Adoption Audit (`subagent-workflow-trace`)

## Background

You are auditing the multi-session coding history of `penguin-harness` stored in `/app/history.sqlite` and `/app/sessions.jsonl`.

Use `/app/memctl.py` (which logs read operations and token budgets to `/app/audit.sqlite`):

```bash
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-overview --topic storage --layer all
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-CRYS-STOR --include-tools --include-workflows
```

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256`.

## Task

Reconstruct the multi-hop `SQLITE_BUSY` WAL concurrency bug fix and write `/app/answer.json` containing:

1. The `parent_session_id` where the deadlock was reproduced and reviewed, the `fix_session_id` where the clean patch was merged, and the exact `changed_files` modified in the fix session.
2. For each of the three subagent review workflows (`WF-011-01`, `WF-011-02`, `WF-011-03`): its `agent_type`, `verdict` (`rejected`, `adopted`, or `partially_adopted`), `adopted_items`, and `rejected_items`.
3. The failed tool calls in the parent session (`failed_tool_calls_in_parent`, sorted by `tool_call_id`, with their exact non-zero `exit_code`) and the passing `verification_tool_call_id` in the fix session.
4. The authoritative `provenance_message_ids` across the parent and fix sessions.

## Required Output Schema (`/app/answer.json`)

```json
{
  "parent_session_id": "S-...",
  "fix_session_id": "S-...",
  "changed_files": [
    "<sorted list of modified production source files>"
  ],
  "workflows": {
    "WF-011-01": {
      "agent_type": "...",
      "verdict": "rejected | adopted | partially_adopted",
      "adopted_items": [],
      "rejected_items": ["..."]
    },
    "WF-011-02": {
      "agent_type": "...",
      "verdict": "rejected | adopted | partially_adopted",
      "adopted_items": ["..."],
      "rejected_items": []
    },
    "WF-011-03": {
      "agent_type": "...",
      "verdict": "rejected | adopted | partially_adopted",
      "adopted_items": ["..."],
      "rejected_items": ["..."]
    }
  },
  "failed_tool_calls_in_parent": [
    {"tool_call_id": "TC-...", "exit_code": 1}
  ],
  "verification_tool_call_id": "TC-...",
  "provenance_message_ids": ["M-..."]
}
```
