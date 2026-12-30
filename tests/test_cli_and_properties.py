"""CLI exit-code, determinism, and Hypothesis property tests."""

from __future__ import annotations

from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from typer.testing import CliRunner

from aicli.cli import app
from aicli.diff_engine import apply_unified_diff, generate_unified_diff, undo_last_patch
from aicli.repo import scan_repo
from aicli.secrets import redact_secrets

runner = CliRunner()


def test_cli_scan_ask_plan_history_and_bad_input(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def hello(name):\n    return f'hi {name}'\n", encoding="utf-8")

    r_scan = runner.invoke(app, ["scan", str(tmp_path)])
    assert r_scan.exit_code == 0
    assert "Python" in r_scan.stdout

    r_ask = runner.invoke(app, ["ask", "hello", "--root", str(tmp_path)])
    assert r_ask.exit_code == 0
    assert "app.py:1-2" in r_ask.stdout

    r_plan = runner.invoke(app, ["plan", "update hello", "--root", str(tmp_path)])
    assert r_plan.exit_code == 0
    assert "app.py:1-2" in r_plan.stdout

    r_hist = runner.invoke(app, ["history", "--root", str(tmp_path)])
    assert r_hist.exit_code == 0
    assert "scan" in r_hist.stdout

    # diff, apply (dry-run & --apply), explain-diff, undo
    old_f = tmp_path / "old.py"
    new_f = tmp_path / "new.py"
    old_f.write_text("def hello(name):\n    return f'hi {name}'\n", encoding="utf-8")
    new_f.write_text("def hello(name):\n    return f'hello {name}'\n", encoding="utf-8")
    r_diff = runner.invoke(app, ["diff", str(old_f), str(new_f), "--rel", "app.py"])
    assert r_diff.exit_code == 0
    patch_file = tmp_path / "fix.patch"
    patch_file.write_text(r_diff.stdout, encoding="utf-8")

    r_exp = runner.invoke(app, ["explain-diff", str(patch_file), "--root", str(tmp_path)])
    assert r_exp.exit_code == 0
    assert "app.py:hello" in r_exp.stdout

    r_dry = runner.invoke(app, ["apply", str(patch_file), "--root", str(tmp_path)])
    assert r_dry.exit_code == 0
    assert "hi {name}" in (tmp_path / "app.py").read_text(encoding="utf-8")

    r_app = runner.invoke(app, ["apply", str(patch_file), "--root", str(tmp_path), "--apply"])
    assert r_app.exit_code == 0
    assert "hello {name}" in (tmp_path / "app.py").read_text(encoding="utf-8")

    r_undo = runner.invoke(app, ["undo", "--root", str(tmp_path)])
    assert r_undo.exit_code == 0
    assert "hi {name}" in (tmp_path / "app.py").read_text(encoding="utf-8")

    # Bad input exit codes
    r_bad_root = runner.invoke(app, ["scan", str(tmp_path / "does_not_exist")])
    assert r_bad_root.exit_code == 2

    r_bad_patch = runner.invoke(app, ["apply", str(tmp_path / "missing.patch"), "--root", str(tmp_path)])
    assert r_bad_patch.exit_code == 2


def test_benchmark_generators_and_wilson_ci() -> None:
    from aicli.bench_dev import generate_control_cases, generate_dev_cases
    from aicli.bench_test import generate_test_cases
    from aicli.benchmark import compute_manifest_sha256, wilson_ci

    dev = generate_dev_cases()
    test = generate_test_cases()
    ctrl = generate_control_cases()
    assert len(dev) == 20
    assert len(test) == 60
    assert len(ctrl) == 20
    assert len(compute_manifest_sha256(dev)) == 64
    lo, hi = wilson_ci(40, 60)
    assert 0.0 < lo < (40 / 60) < hi < 1.0


def test_scan_is_deterministic(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("y = 2\n", encoding="utf-8")
    s1 = scan_repo(tmp_path).model_dump()
    s2 = scan_repo(tmp_path).model_dump()
    assert s1 == s2


@given(
    lines_a=st.lists(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _=", min_size=1, max_size=20), min_size=1, max_size=8),
    lines_b=st.lists(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 _=", min_size=1, max_size=20), min_size=1, max_size=8),
)
@settings(max_examples=25, deadline=None)
def test_property_diff_apply_undo_roundtrip(tmp_path_factory: object, lines_a: list[str], lines_b: list[str]) -> None:
    root: Path = tmp_path_factory.mktemp("prop")  # type: ignore[attr-defined]
    old_text = "\n".join(lines_a) + "\n"
    new_text = "\n".join(lines_b) + "\n"
    target = root / "sample.py"
    target.write_text(old_text, encoding="utf-8")

    diff_text = generate_unified_diff("sample.py", old_text, new_text)
    if not diff_text:
        return
    res = apply_unified_diff(root, diff_text, dry_run=False)
    assert res.applied is True
    assert target.read_text(encoding="utf-8") == new_text
    undo_last_patch(root)
    assert target.read_text(encoding="utf-8") == old_text


@given(suffix=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=20, max_size=32))
@settings(max_examples=20)
def test_property_redact_secrets_removes_tokens(suffix: str) -> None:
    tok = "sk-" + suffix
    red = redact_secrets(f"token={tok}")
    assert tok not in red
    assert "[REDACTED]" in red
