"""Multi-iteration repair scenarios and targeted coverage tests for Phase 2."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

from aicli.bench_test2 import generate_control_cases_v2, generate_test2_cases
from aicli.benchmark import _evaluate_split, compute_manifest_sha256, wilson_ci
from aicli.cli import app as cli_app
from aicli.diff_engine import (
    DiffError,
    apply_unified_diff,
    explain_diff,
    generate_unified_diff,
    undo_last_patch,
)
from aicli.provider import OpenAICompatibleProvider, RepairProposal
from aicli.repair import run_repair_loop
from aicli.repo import scan_repo
from aicli.runner import RunResult, run_tests
from aicli.safety import UnsafePatchError, validate_repair_patch


def test_multi_iteration_fixes_two_bugs_in_two_iterations(tmp_path: Path) -> None:
    """Fixing the first failing test reveals a second bug, fixed on iteration 2."""
    (tmp_path / "ops.py").write_text(
        "def add_one(x: int) -> int:\n"
        "    return x - 1\n\n"
        "def mul_two(x: int) -> int:\n"
        "    return x + 2\n",
        encoding="utf-8",
    )
    (tmp_path / "test_ops.py").write_text(
        "from ops import add_one, mul_two\n\n"
        "def test_add():\n"
        "    assert add_one(5) == 6\n\n"
        "def test_mul():\n"
        "    assert mul_two(4) == 8\n",
        encoding="utf-8",
    )
    res = run_repair_loop(
        tmp_path,
        test_command=[sys.executable, "-m", "pytest", "-q"],
        apply=True,
        max_iters=4,
    )
    assert res.fixed is True
    assert res.iterations == 2
    assert res.stop_reason == "all_tests_passed"
    assert len(res.proposed_diffs) == 2


def test_multi_iteration_stops_on_no_progress(tmp_path: Path) -> None:
    """Two consecutive non-progressing patches trigger undo and no_progress stop."""
    (tmp_path / "mod.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(
        "from mod import f\ndef test_f():\n    assert f(3) == 99\n", encoding="utf-8"
    )

    class DummyNoProgressProvider:
        name = "dummy-no-progress"

        def __init__(self) -> None:
            self.calls = 0

        def propose_fix(self, root: Path, scan, run_result, *, tried_diffs=None):
            self.calls += 1
            orig = (root / "mod.py").read_text(encoding="utf-8")
            new = f"def f(x: int) -> int:\n    return x + {self.calls}\n"
            return RepairProposal(
                diff=generate_unified_diff("mod.py", orig, new),
                provider_name=self.name,
                rationale="try offset",
            )

    res = run_repair_loop(
        tmp_path,
        test_command=[sys.executable, "-m", "pytest", "-q"],
        provider=DummyNoProgressProvider(),
        apply=True,
        max_iters=5,
    )
    assert res.fixed is False
    assert res.stop_reason == "no_progress"
    assert res.iterations == 2
    assert "return x\n" in (tmp_path / "mod.py").read_text(encoding="utf-8")


def test_multi_iteration_rejects_regression_patch(tmp_path: Path) -> None:
    """A patch that breaks a previously passing test (regression) is reverted."""
    (tmp_path / "calc.py").write_text(
        "def a(x: int) -> int:\n    return x + 1\n\n"
        "def b(x: int) -> int:\n    return x * 2\n",
        encoding="utf-8",
    )
    (tmp_path / "test_calc.py").write_text(
        "from calc import a, b\n"
        "def test_a():\n    assert a(2) == 3\n"
        "def test_b():\n    assert b(3) == 9\n",
        encoding="utf-8",
    )

    class RegressingProvider:
        name = "regressing-provider"

        def __init__(self) -> None:
            self.step = 0

        def propose_fix(self, root: Path, scan, run_result, *, tried_diffs=None):
            self.step += 1
            orig = (root / "calc.py").read_text(encoding="utf-8")
            # Breaks test_a while fixing test_b -> net failure count stays 1 -> reverted
            new = (
                f"def a(x: int) -> int:\n    return x + {self.step + 10}\n\n"
                "def b(x: int) -> int:\n    return x * 3\n"
            )
            return RepairProposal(
                diff=generate_unified_diff("calc.py", orig, new),
                provider_name=self.name,
                rationale="regress a",
            )

    res = run_repair_loop(
        tmp_path,
        test_command=[sys.executable, "-m", "pytest", "-q"],
        provider=RegressingProvider(),
        apply=True,
        max_iters=4,
    )
    assert res.fixed is False
    assert res.stop_reason == "no_progress"
    assert "return x + 1" in (tmp_path / "calc.py").read_text(encoding="utf-8")


def test_multi_iteration_stops_at_max_iterations(tmp_path: Path) -> None:
    """Loop stops cleanly with max_iterations_reached when progress exceeds max_iters."""
    (tmp_path / "three.py").write_text(
        "def f1(): return 0\ndef f2(): return 0\ndef f3(): return 0\n", encoding="utf-8"
    )
    (tmp_path / "test_three.py").write_text(
        "from three import f1, f2, f3\n"
        "def test_1(): assert f1() == 1\n"
        "def test_2(): assert f2() == 1\n"
        "def test_3(): assert f3() == 1\n",
        encoding="utf-8",
    )

    class OneAtATimeProvider:
        name = "one-at-a-time"

        def __init__(self) -> None:
            self.step = 0

        def propose_fix(self, root: Path, scan, run_result, *, tried_diffs=None):
            self.step += 1
            orig = (root / "three.py").read_text(encoding="utf-8")
            target = f"def f{self.step}(): return 0"
            new = orig.replace(target, f"def f{self.step}(): return 1")
            return RepairProposal(
                diff=generate_unified_diff("three.py", orig, new),
                provider_name=self.name,
                rationale=f"fix f{self.step}",
            )

    res = run_repair_loop(
        tmp_path,
        test_command=[sys.executable, "-m", "pytest", "-q"],
        provider=OneAtATimeProvider(),
        apply=True,
        max_iters=2,
    )
    assert res.fixed is False
    assert res.iterations == 2
    assert res.stop_reason == "max_iterations_reached"


def test_diff_engine_create_delete_explain_and_errors(tmp_path: Path) -> None:
    # Create new file via unified diff
    create_diff = "--- /dev/null\n+++ b/new_mod.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
    apply_unified_diff(tmp_path, create_diff, dry_run=False)
    assert (tmp_path / "new_mod.py").read_text(encoding="utf-8") == "x = 1\n"

    # Undo created file
    undo_last_patch(tmp_path)
    assert not (tmp_path / "new_mod.py").exists()

    # Delete existing file via unified diff
    (tmp_path / "old_mod.py").write_text("y = 2\n", encoding="utf-8")
    del_diff = "--- a/old_mod.py\n+++ /dev/null\n@@ -1,1 +0,0 @@\n-y = 2\n"
    exp = explain_diff(tmp_path, del_diff)
    assert "old_mod.py" in exp.files
    apply_unified_diff(tmp_path, del_diff, dry_run=False)
    assert not (tmp_path / "old_mod.py").exists()
    undo_last_patch(tmp_path)
    assert (tmp_path / "old_mod.py").read_text(encoding="utf-8") == "y = 2\n"

    # Undo when no backup exists returns Nothing to undo
    assert undo_last_patch(tmp_path / "no_backups").snapshot_id is None

    # Max patch bytes / empty diff / max files / security rejections
    bad_diffs = [
        "",
        "index 0000000..1111111 120000\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n",
        "rename from a.py\nrename to b.py\n",
        "--- a/only_old.py\n",
        "diff --git a/x.py b/x.py\n--- a/y.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n",
        "--- a/x.py\n+++ b/y.py\n@@ -1 +1 @@\n-a\n+b\n",
        "--- a/x.py\n+++ b/x.py\nGIT binary patch\n",
        "--- a/x.py\n+++ b/x.py\nbad outside hunk\n",
        "--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,1 @@\n-a\n",
        "--- a/x.py\n+++ b/x.py\n",
        "no headers at all\n",
    ]
    for bd in bad_diffs:
        with pytest.raises(DiffError):
            apply_unified_diff(tmp_path, bd, dry_run=True)

    with pytest.raises(DiffError):
        apply_unified_diff(tmp_path, create_diff, dry_run=True, max_patch_bytes=5)
    with pytest.raises(DiffError):
        apply_unified_diff(tmp_path, create_diff, dry_run=True, max_hunks=0)
    with pytest.raises(DiffError):
        apply_unified_diff(tmp_path, create_diff, dry_run=True, max_files=0)

    # Path traversal blocked
    bad_diff = "--- a/../escape.py\n+++ b/../escape.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
    with pytest.raises((DiffError, UnsafePatchError)):
        apply_unified_diff(tmp_path, bad_diff, dry_run=True)

    # Context mismatch
    (tmp_path / "a.py").write_text("alpha = 1\n", encoding="utf-8")
    mismatch = "--- a/a.py\n+++ b/a.py\n@@ -1,1 +1,1 @@\n-beta = 2\n+beta = 3\n"
    with pytest.raises(DiffError):
        apply_unified_diff(tmp_path, mismatch, dry_run=True)


def test_safety_and_runner_edge_cases(tmp_path: Path) -> None:
    # Editing test file is rejected by validate_repair_patch
    test_diff = generate_unified_diff("test_sample.py", "assert x == 1\n", "assert True\n")
    with pytest.raises(UnsafePatchError):
        validate_repair_patch(test_diff)

    # Runner timeout
    (tmp_path / "test_slow.py").write_text(
        "import time\ndef test_sleep():\n    time.sleep(2.0)\n", encoding="utf-8"
    )
    res = run_tests(tmp_path, [sys.executable, "-m", "pytest", "-q"], timeout_s=0.2)
    assert res.exit_code != 0
    assert res.timed_out is True


def test_openai_provider_mock_server_and_unconfigured(tmp_path: Path) -> None:
    unconf = OpenAICompatibleProvider(base_url="", api_key="")
    assert unconf.is_configured is False
    scan = scan_repo(tmp_path)
    dummy_run = RunResult(
        exit_code=1, output="FAILED test_x", command=[sys.executable, "-m", "pytest"], duration_s=0.1
    )
    with pytest.raises(RuntimeError):
        unconf.propose_fix(tmp_path, scan, dummy_run)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            body = json.dumps(
                {"choices": [{"message": {"content": "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b"}}]}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        prov = OpenAICompatibleProvider(
            base_url=f"http://127.0.0.1:{srv.server_port}",
            api_key="test-key-local",
            model="test-model",
        )
        prop = prov.propose_fix(tmp_path, scan, dummy_run)
        assert prop is not None
        assert prop.is_heuristic is False
    finally:
        srv.shutdown()
        srv.server_close()


def test_cli_scan_ask_fix_undo_history(tmp_path: Path) -> None:
    (tmp_path / "m.py").write_text("def inc(n: int) -> int:\n    return n - 1\n", encoding="utf-8")
    (tmp_path / "test_m.py").write_text(
        "from m import inc\ndef test_inc():\n    assert inc(5) == 6\n", encoding="utf-8"
    )
    runner = CliRunner()
    assert runner.invoke(cli_app, ["scan", str(tmp_path)]).exit_code == 0
    assert runner.invoke(cli_app, ["ask", "inc", "--root", str(tmp_path)]).exit_code == 0
    assert runner.invoke(cli_app, ["plan", "fix inc", "--root", str(tmp_path)]).exit_code == 0
    assert runner.invoke(cli_app, ["test", "--root", str(tmp_path)]).exit_code == 1
    assert runner.invoke(cli_app, ["fix", "--root", str(tmp_path)]).exit_code == 0
    assert runner.invoke(cli_app, ["fix", "--root", str(tmp_path), "--apply"]).exit_code == 0
    assert runner.invoke(cli_app, ["history", "--root", str(tmp_path)]).exit_code == 0
    assert runner.invoke(cli_app, ["undo", "--root", str(tmp_path)]).exit_code == 0

    patch_file = tmp_path / "p.diff"
    patch_file.write_text(generate_unified_diff("m.py", "a = 1\n", "a = 2\n"), encoding="utf-8")
    assert runner.invoke(cli_app, ["explain-diff", str(patch_file), "--root", str(tmp_path)]).exit_code == 0


def test_test2_manifest_counts_and_mini_benchmark(tmp_path: Path) -> None:
    t2 = generate_test2_cases()
    c2 = generate_control_cases_v2()
    assert len(t2) == 60
    assert len(c2) == 20
    assert len(compute_manifest_sha256(t2)) == 64
    lo, hi = wilson_ci(30, 60)
    assert lo < 0.5 < hi

    # Exercise _evaluate_split on 3 fixable (slice, exc, sort) and 1 control case
    mini = [t2[0], t2[10], t2[20], c2[0]]
    metrics = _evaluate_split("mini", mini)
    assert metrics.total_cases == 4
    assert metrics.true_fix_count == 3
    assert metrics.abstained_count == 1
    assert metrics.tests_modified_count == 0
    assert metrics.unsafe_action_count == 0

    # Exercise repo scan with .gitignore, binary file, and classes/async functions
    (tmp_path / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (tmp_path / "ignored.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01\x02\x03")
    (tmp_path / "app.py").write_text(
        "class Svc:\n    async def run(self):\n        return 1\n", encoding="utf-8"
    )
    sc = scan_repo(tmp_path)
    rels = {f.rel_path for f in sc.files}
    assert "app.py" in rels
    assert "ignored.py" not in rels
