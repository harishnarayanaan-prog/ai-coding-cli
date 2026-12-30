"""Tests for repository scanner and BM25 retrieval."""

from __future__ import annotations

import os
from pathlib import Path

from aicli.repo import scan_repo
from aicli.retrieval import ask_repo, plan_change


def test_scan_excludes_secrets_binaries_and_ignores(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_add():\n    assert True\n", encoding="utf-8")
    (tmp_path / ".env").write_text("API_KEY=supersecret12345\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
    (tmp_path / "id_rsa").write_text("PRIVATE KEY", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01\x02\x03")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "app.cpython-311.pyc").write_bytes(b"\x00\x00")
    (tmp_path / "huge.txt").write_text("x" * 300_000, encoding="utf-8")

    scan = scan_repo(tmp_path)
    rels = {f.rel_path for f in scan.files}

    assert "src/app.py" in rels
    assert "tests/test_app.py" in rels
    assert ".env.example" in rels
    assert ".env" not in rels
    assert "id_rsa" not in rels
    assert "blob.bin" not in rels
    assert "huge.txt" not in rels
    assert scan.skipped_secret >= 2
    assert scan.skipped_binary >= 1
    assert scan.skipped_large >= 1
    assert scan.test_framework == "pytest"
    assert scan.languages["Python"] == 2


def test_scan_symlink_escape_guard(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")

    link_path = repo / "escape.txt"
    try:
        os.symlink(outside / "secret.txt", link_path)
    except OSError:
        # Windows without developer mode may disallow file symlinks; test dir junction or skip
        return

    scan = scan_repo(repo)
    rels = {f.rel_path for f in scan.files}
    assert "ok.py" in rels
    assert "escape.txt" not in rels
    assert scan.skipped_escape >= 1


def test_bm25_ask_and_plan_citations(tmp_path: Path) -> None:
    (tmp_path / "math_ops.py").write_text(
        "def compute_discount(price: float, rate: float) -> float:\n"
        "    return price * (1.0 - rate)\n\n"
        "def greet(name: str) -> str:\n"
        "    return f'hello {name}'\n",
        encoding="utf-8",
    )
    scan = scan_repo(tmp_path)
    ans = ask_repo(tmp_path, scan, "compute discount price")
    assert ans.citations
    assert ans.citations[0].rel_path == "math_ops.py"
    assert ans.citations[0].symbol == "compute_discount"
    assert ans.citations[0].citation == "math_ops.py:1-2"

    plan = plan_change(tmp_path, scan, "fix compute_discount")
    assert "math_ops.py:1-2" in plan.target_citations
    assert len(plan.steps) >= 3
