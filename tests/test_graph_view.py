"""Unit, live, and performance tests for PR-2: Stratified Graph View, lossy baselines, and Memory Tax."""

from __future__ import annotations

import hashlib
import importlib
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

build_corpus_mod = importlib.import_module("corpus.build_corpus")
build_graph_mod = importlib.import_module("corpus.build_graph_view")
lossy_mod = importlib.import_module("corpus.lossy_baselines")
memctl_mod = importlib.import_module("corpus.memctl")

build_corpus = build_corpus_mod.build_corpus
build_graph_view = build_graph_mod.build_graph_view
VALID_LAYERS = build_graph_mod.VALID_LAYERS
evaluate_memory_tax = lossy_mod.evaluate_memory_tax
export_lossy_baselines = lossy_mod.export_lossy_baselines
connect_readonly_history = memctl_mod.connect_readonly_history
memctl_main = memctl_mod.main
run_graph_overview = memctl_mod.run_graph_overview
run_graph_walk = memctl_mod.run_graph_walk
run_drill_down = memctl_mod.run_drill_down


def _sha256_hex(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def graph_corpus_dir(tmp_path: Path) -> Path:
    out = tmp_path / "bench_corpus"
    build_corpus(out, seed=20261208)
    build_graph_view(out / "history.sqlite")
    return out


def test_graph_pointer_and_superseded_integrity(graph_corpus_dir: Path) -> None:
    db_path = graph_corpus_dir / "history.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"

        nodes = conn.execute("SELECT * FROM graph_nodes").fetchall()
        assert len(nodes) >= 30

        present_layers = {r["layer"] for r in nodes}
        assert present_layers == set(VALID_LAYERS)

        node_by_id = {r["node_id"]: r for r in nodes}
        superseded_nodes = [r for r in nodes if r["status"] == "superseded"]
        assert len(superseded_nodes) >= 4
        for sn in superseded_nodes:
            target_id = sn["superseded_by"]
            assert target_id is not None
            assert target_id in node_by_id
            assert node_by_id[target_id]["status"] == "active"

        active_msgs = {
            r[0]
            for r in conn.execute("SELECT message_id FROM messages WHERE is_active = 1").fetchall()
        }
        all_sessions = {
            r[0] for r in conn.execute("SELECT session_id FROM sessions").fetchall()
        }
        all_tools = {
            r[0] for r in conn.execute("SELECT tool_call_id FROM tool_calls").fetchall()
        }
        all_workflows = {
            r[0] for r in conn.execute("SELECT workflow_id FROM workflows").fetchall()
        }

        for n in nodes:
            ptr = json.loads(n["source_pointer_json"])
            msg_ids = ptr.get("message_ids", [])
            sess_ids = ptr.get("session_ids", [])
            tc_ids = ptr.get("tool_call_ids", [])
            wf_ids = ptr.get("workflow_ids", [])

            assert len(msg_ids) >= 1 or len(wf_ids) >= 1
            for mid in msg_ids:
                assert mid in active_msgs, f"Node {n['node_id']} points to missing/inactive message {mid}"
            for sid in sess_ids:
                assert sid in all_sessions, f"Node {n['node_id']} points to missing session {sid}"
            for tid in tc_ids:
                assert tid in all_tools, f"Node {n['node_id']} points to missing tool_call {tid}"
            for wid in wf_ids:
                assert wid in all_workflows, f"Node {n['node_id']} points to missing workflow {wid}"

        edges = conn.execute("SELECT * FROM graph_edges").fetchall()
        relations = {e["relation"] for e in edges}
        assert {"replaces", "enriches", "confirms", "challenges"}.issubset(relations)
    finally:
        conn.close()


def test_memctl_graph_subcommands(graph_corpus_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = graph_corpus_dir / "history.sqlite"
    audit_path = graph_corpus_dir / "audit.sqlite"
    sha_before = _sha256_hex(db_path)

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "graph-overview",
                "--layer",
                "Crystal",
            ]
        )
        == 0
    )
    ov_out = json.loads(capsys.readouterr().out)
    assert ov_out["rows_returned"] == 5
    assert ov_out["tokens_read"] == sum(r["token_cost"] for r in ov_out["results"])

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "graph-walk",
                "GN-EVO-INDEX-V2",
                "--direction",
                "both",
                "--depth",
                "1",
            ]
        )
        == 0
    )
    walk_out = json.loads(capsys.readouterr().out)
    reached_ids = {r["node_id"] for r in walk_out["results"]}
    assert {
        "GN-EVO-INDEX-V2",
        "GN-EVO-INDEX-V1",
        "GN-EVO-INDEX-CONFIRM",
        "GN-EVO-INDEX-V3",
    }.issubset(reached_ids)

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "drill-down",
                "GN-UNIT-WATCH-REJ",
                "--include-tools",
                "--include-workflows",
            ]
        )
        == 0
    )
    drill_out = json.loads(capsys.readouterr().out)
    ev_types = {r["evidence_type"] for r in drill_out["results"]}
    assert ev_types == {"message", "tool_call", "workflow"}

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "graph-walk",
                "GN-DOES-NOT-EXIST",
            ]
        )
        == 0
    )
    missing_walk = json.loads(capsys.readouterr().out)
    assert missing_walk["rows_returned"] == 0
    assert missing_walk["tokens_read"] == 0

    assert _sha256_hex(db_path) == sha_before
    sha_check = subprocess.run(
        ["sha256sum", "--check", str(graph_corpus_dir / "data.sha256")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert sha_check.returncode == 0, sha_check.stderr


def test_lossy_baselines_and_memory_tax(graph_corpus_dir: Path) -> None:
    db_path = graph_corpus_dir / "history.sqlite"
    summary = export_lossy_baselines(db_path, graph_corpus_dir)

    atomic_path = Path(summary["atomic_facts_path"])
    rolling_path = Path(summary["rolling_summary_path"])
    assert atomic_path.exists()
    assert rolling_path.exists()

    atomic_data = json.loads(atomic_path.read_text(encoding="utf-8"))
    rolling_data = json.loads(rolling_path.read_text(encoding="utf-8"))
    assert atomic_data["evidence_loss_stats"]["evidence_loss_rate"] > 0.50
    assert rolling_data["evidence_loss_stats"]["evidence_loss_rate"] > 0.50

    report = summary["memory_tax_report"]
    assert report["raw_fts5"]["accuracy"] == 1.0
    assert report["atomic_facts"]["memory_tax"] > 0.50
    assert report["atomic_facts"]["net_value"] < 0.0
    assert report["rolling_summary"]["memory_tax"] > 0.50
    assert report["rolling_summary"]["net_value"] < 0.0


def test_token_budget_reduction(graph_corpus_dir: Path) -> None:
    db_path = graph_corpus_dir / "history.sqlite"
    fts_audit = graph_corpus_dir / "audit_fts.sqlite"
    graph_audit = graph_corpus_dir / "audit_graph.sqlite"

    t0 = time.perf_counter()
    report = evaluate_memory_tax(db_path, audit_db_path=graph_audit)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms <= 50.0, f"Graph View evaluation took {elapsed_ms:.2f}ms (> 50ms limit)"

    raw_metrics = report["raw_fts5"]
    graph_metrics = report["stratified_graph_view"]

    assert raw_metrics["accuracy"] == 1.0
    assert graph_metrics["accuracy"] == 1.0
    assert graph_metrics["memory_tax"] == 0.0
    assert graph_metrics["token_savings_ratio"] >= 0.35

    raw_tokens = int(raw_metrics["tokens_read"])
    graph_tokens = int(graph_metrics["tokens_read"])
    assert graph_tokens <= int(raw_tokens * 0.65)

    audit_conn = sqlite3.connect(str(graph_audit))
    try:
        fts_logged = audit_conn.execute(
            "SELECT SUM(tokens_read) FROM query_audit_log WHERE channel = 'fts'"
        ).fetchone()[0]
        graph_logged = audit_conn.execute(
            "SELECT SUM(tokens_read) FROM query_audit_log WHERE channel IN ('graph-overview', 'drill-down')"
        ).fetchone()[0]
        assert fts_logged == raw_tokens
        assert graph_logged == graph_tokens
        assert (1.0 - (graph_logged / fts_logged)) >= 0.35
    finally:
        audit_conn.close()
        fts_audit.unlink(missing_ok=True)
