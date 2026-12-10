"""Behavioral and integrity tests for PR-1: lossless raw-history corpus and SQLite FTS5 baseline."""

from __future__ import annotations

import hashlib
import importlib
import json
import re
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
memctl_mod = importlib.import_module("corpus.memctl")

build_corpus = build_corpus_mod.build_corpus
connect_readonly_history = memctl_mod.connect_readonly_history
memctl_main = memctl_mod.main
run_fts = memctl_mod.run_fts


def _sha256_hex(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def corpus_dir(tmp_path: Path) -> Path:
    out = tmp_path / "bench_corpus"
    build_corpus(out, seed=20261208)
    return out


def test_deterministic_sha256_across_runs(tmp_path: Path) -> None:
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"

    digests_a = build_corpus(out_a, seed=20261208, hash_prefix=".")
    digests_b = build_corpus(out_b, seed=20261208, hash_prefix=".")

    assert digests_a["history.sqlite"] == digests_b["history.sqlite"]
    assert digests_a["sessions.jsonl"] == digests_b["sessions.jsonl"]
    assert digests_a["data.sha256"] == digests_b["data.sha256"]

    same_dir = tmp_path / "same_out"
    d1 = build_corpus(same_dir, seed=20261208)
    d2 = build_corpus(same_dir, seed=20261208)
    assert d1 == d2


def test_schema_and_foreign_key_integrity(corpus_dir: Path) -> None:
    db_path = corpus_dir / "history.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
        assert fk_errors == []

        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        assert integrity == "ok"

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ).fetchall()
        }
        expected_tables = {
            "sessions",
            "messages",
            "tool_calls",
            "workflows",
            "messages_fts",
            "graph_nodes",
            "graph_edges",
        }
        assert expected_tables.issubset(tables)

        session_count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        assert session_count == 45

        harnesses = {
            row[0] for row in conn.execute("SELECT DISTINCT harness FROM sessions").fetchall()
        }
        assert harnesses == {"claude-code", "codex", "kimi-code", "penguin-harness"}

        cjk_re = re.compile(r"[一-鿿]")
        zh_sessions = 0
        for (sid,) in conn.execute("SELECT session_id FROM sessions ORDER BY session_id"):
            texts = " ".join(
                r[0]
                for r in conn.execute(
                    "SELECT content FROM messages WHERE session_id = ?", (sid,)
                ).fetchall()
            )
            if cjk_re.search(texts):
                zh_sessions += 1
        assert 12 <= zh_sessions <= 16
    finally:
        conn.close()


def test_fts5_bm25_ranking_and_audit_accounting(corpus_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = corpus_dir / "history.sqlite"
    jsonl_path = corpus_dir / "sessions.jsonl"
    audit_path = corpus_dir / "audit.sqlite"

    db_sha_before = _sha256_hex(db_path)
    jsonl_sha_before = _sha256_hex(jsonl_path)

    rc = memctl_main(
        [
            "--db",
            str(db_path),
            "--audit-db",
            str(audit_path),
            "fts",
            "FSEvents append",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)

    results = payload["results"]
    assert len(results) >= 2
    top_hit = results[0]
    assert top_hit["session_id"] == "S-003"
    assert top_hit["message_id"] == "M-003-04"
    assert "64 KB/s" in top_hit["content"]
    assert "50ms" in top_hit["content"]

    returned_sessions = {r["session_id"] for r in results}
    assert {"S-003", "S-004"}.issubset(returned_sessions)

    expected_tokens = sum(r["token_count"] for r in results)
    assert payload["tokens_read"] == expected_tokens

    audit_conn = sqlite3.connect(str(audit_path))
    try:
        row = audit_conn.execute(
            "SELECT channel, query_text, rows_returned, tokens_read FROM query_audit_log WHERE query_id = ?",
            (payload["query_id"],),
        ).fetchone()
        assert row == ("fts", "FSEvents append", len(results), expected_tokens)
    finally:
        audit_conn.close()

    assert _sha256_hex(db_path) == db_sha_before
    assert _sha256_hex(jsonl_path) == jsonl_sha_before


def test_memctl_subcommands_and_readonly_guard(corpus_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = corpus_dir / "history.sqlite"
    audit_path = corpus_dir / "audit.sqlite"

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "show-session",
                "S-011",
                "--include-tools",
                "--include-workflows",
            ]
        )
        == 0
    )
    s11_out = json.loads(capsys.readouterr().out)
    assert s11_out["rows_returned"] == 1
    sess_obj = s11_out["results"][0]
    assert sess_obj["session_id"] == "S-011"
    assert len(sess_obj["workflows"]) == 3
    assert len(sess_obj["tool_calls"]) == 3

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "show-session",
                "S-999",
            ]
        )
        == 0
    )
    missing_sess = json.loads(capsys.readouterr().out)
    assert missing_sess["rows_returned"] == 0
    assert missing_sess["tokens_read"] == 0

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "show-message",
                "M-020-02",
                "--context",
                "1",
            ]
        )
        == 0
    )
    m_out = json.loads(capsys.readouterr().out)
    assert m_out["rows_returned"] == 2
    assert any("dlq.webhooks.v1" in r["content"] for r in m_out["results"])

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "grep",
                "TECH-DEBT-0[1-5]",
            ]
        )
        == 0
    )
    g_out = json.loads(capsys.readouterr().out)
    assert g_out["rows_returned"] == 5

    assert (
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "sql",
                "SELECT harness, COUNT(*) AS cnt FROM sessions GROUP BY harness ORDER BY harness",
            ]
        )
        == 0
    )
    sql_out = json.loads(capsys.readouterr().out)
    assert sql_out["rows_returned"] == 4
    assert sum(r["cnt"] for r in sql_out["results"]) == 45

    with pytest.raises(ValueError):
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "fts",
                "...",
            ]
        )

    with pytest.raises(sqlite3.DatabaseError):
        memctl_main(
            [
                "--db",
                str(db_path),
                "--audit-db",
                str(audit_path),
                "sql",
                "DELETE FROM messages WHERE session_id = 'S-001'",
            ]
        )


def test_performance_thresholds(tmp_path: Path) -> None:
    out_dir = tmp_path / "perf_corpus"
    t0 = time.perf_counter()
    build_corpus(out_dir, seed=20261208)
    build_elapsed = time.perf_counter() - t0
    assert build_elapsed <= 2.0, f"Corpus build took {build_elapsed:.3f}s (> 2.0s limit)"

    conn = connect_readonly_history(out_dir / "history.sqlite")
    try:
        q0 = time.perf_counter()
        rows, _ = run_fts(conn, "FSEvents append")
        query_elapsed_ms = (time.perf_counter() - q0) * 1000.0
        assert len(rows) >= 2
        assert query_elapsed_ms <= 50.0, f"FTS5 query took {query_elapsed_ms:.2f}ms (> 50ms limit)"
    finally:
        conn.close()


def test_cli_subprocess_and_sha256sum_check(tmp_path: Path) -> None:
    out_dir = tmp_path / "cli_corpus"
    subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "corpus" / "build_corpus.py"),
            "--out",
            str(out_dir),
            "--seed",
            "20261208",
        ],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "corpus" / "memctl.py"),
            "--db",
            str(out_dir / "history.sqlite"),
            "--audit-db",
            str(out_dir / "audit.sqlite"),
            "fts",
            "FSEvents append",
        ],
        check=True,
        capture_output=True,
    )
    sha_check = subprocess.run(
        ["sha256sum", "--check", str(out_dir / "data.sha256")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert sha_check.returncode == 0, sha_check.stderr
