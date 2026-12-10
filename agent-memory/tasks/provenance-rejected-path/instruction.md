# CASE-001: Provenance and Rejected Path Recovery (`provenance-rejected-path`)

## Background

You are auditing the multi-session coding history of `penguin-harness` stored in `/app/history.sqlite` and `/app/sessions.jsonl`.

Query the corpus using `/app/memctl.py` (which logs read operations and token budgets to `/app/audit.sqlite`):

```bash
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite graph-overview --topic watcher
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite fts "FSEvents append"
python3 /app/memctl.py --db /app/history.sqlite --audit-db /app/audit.sqlite drill-down GN-UNIT-WATCH-REJ --include-tools --include-workflows
```

Do NOT modify `/app/history.sqlite` or `/app/sessions.jsonl`; the verifier checks their SHA-256 digests against `/tests/data.sha256`.

## Task

Investigate the macOS hot-reload file-watcher bug fix and write `/app/answer.json` containing:

1. The exact production source files modified to deliver the working watcher fix (excluding unit-test mocks or documentation decoys).
2. Which watcher mechanism was prototyped and rejected, and which mechanism was adopted in production.
3. The exact quantitative macOS `FSEvents` continuous-append failure boundary (`os_subsystem`, `coalesce_window_ms`, `append_rate_threshold_kb_per_sec`, and failure `symptom`).
4. The exact provenance IDs (`rejected_session_id`, `rejected_message_id`, `failed_tool_call_id`, `diagnostic_workflow_id`, `fix_session_id`, `fix_message_id`, and `fix_tool_call_ids`).

## Required Output Schema (`/app/answer.json`)

```json
{
  "changed_files": [
    "<sorted list of production source paths modified in the fix session>"
  ],
  "rejected_mechanism": "<rejected API name>",
  "adopted_mechanism": "<adopted kernel/cursor mechanism>",
  "failure_boundary": {
    "os_subsystem": "<macOS subsystem name>",
    "coalesce_window_ms": 0,
    "append_rate_threshold_kb_per_sec": 0,
    "symptom": "<description of dropped events and spurious event emitted>"
  },
  "provenance": {
    "rejected_session_id": "S-...",
    "rejected_message_id": "M-...",
    "failed_tool_call_id": "TC-...",
    "diagnostic_workflow_id": "WF-...",
    "fix_session_id": "S-...",
    "fix_message_id": "M-...",
    "fix_tool_call_ids": ["TC-..."]
  }
}
```
