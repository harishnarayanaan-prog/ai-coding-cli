"""Typer CLI for aicli: scan, ask, plan, diff, apply, undo, test, fix, bench, history, explain-diff."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from aicli.diff_engine import (
    DiffError,
    apply_unified_diff,
    explain_diff,
    generate_unified_diff,
    undo_last_patch,
)
from aicli.history import append_history, read_history
from aicli.repair import run_repair_loop
from aicli.repo import scan_repo
from aicli.retrieval import ask_repo, plan_change
from aicli.runner import CommandValidationError, run_tests
from aicli.safety import UnsafePatchError, validate_repair_patch

app = typer.Typer(
    name="aicli",
    help="Local offline-first coding assistant (scripted heuristics, no LLM by default).",
    no_args_is_help=True,
)


def _resolve_root(root: Path) -> Path:
    if not root.exists() or not root.is_dir():
        typer.echo(f"Error: repository root does not exist: {root}", err=True)
        raise typer.Exit(code=2)
    return root.resolve()


@app.command()
def scan(
    root: Annotated[Path, typer.Argument(help="Repository root directory")] = Path("."),
    json_out: Annotated[bool, typer.Option("--json", help="Emit JSON output")] = False,
) -> None:
    """Scan a repository and summarize languages, test framework, and entry points."""
    r = _resolve_root(root)
    result = scan_repo(r)
    append_history(r, "scan", f"scanned {len(result.files)} files")
    if json_out:
        typer.echo(result.model_dump_json(indent=2))
        return
    typer.echo(f"Root: {result.root}")
    typer.echo(f"Files: {len(result.files)} (skipped: binary={result.skipped_binary}, secret={result.skipped_secret}, large={result.skipped_large}, escape={result.skipped_escape})")
    typer.echo(f"Languages: {result.languages}")
    typer.echo(f"Test framework: {result.test_framework}")
    typer.echo(f"Entry points: {result.entry_points}")


@app.command()
def ask(
    query: Annotated[str, typer.Argument(help="Question or symbol query")],
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
    top_k: Annotated[int, typer.Option("--top-k", "-k", help="Max citations")] = 5,
) -> None:
    """Answer a question about the repository with path:start-end citations."""
    r = _resolve_root(root)
    s = scan_repo(r)
    res = ask_repo(r, s, query, top_k=top_k)
    append_history(r, "ask", f"query={query!r}, hits={len(res.citations)}")
    typer.echo(res.summary)
    for hit in res.citations:
        typer.echo(f"  - {hit.citation} [{hit.symbol}] (score={hit.score})")


@app.command()
def plan(
    goal: Annotated[str, typer.Argument(help="Change goal description")],
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
) -> None:
    """Create a read-only change plan grounded in repository citations."""
    r = _resolve_root(root)
    s = scan_repo(r)
    res = plan_change(r, s, goal)
    append_history(r, "plan", f"goal={goal!r}")
    typer.echo(f"Goal: {res.goal}")
    typer.echo(f"Test framework: {res.test_framework}")
    for idx, step in enumerate(res.steps, start=1):
        typer.echo(f"  {idx}. {step}")


@app.command()
def diff(
    old_file: Annotated[Path, typer.Argument(help="Original file")],
    new_file: Annotated[Path, typer.Argument(help="Modified file")],
    rel_path: Annotated[str, typer.Option("--rel", help="Relative path label")] = "",
) -> None:
    """Generate a unified diff between two files."""
    if not old_file.is_file() or not new_file.is_file():
        typer.echo("Error: both files must exist.", err=True)
        raise typer.Exit(code=2)
    label = rel_path or old_file.name
    out = generate_unified_diff(
        label,
        old_file.read_text(encoding="utf-8"),
        new_file.read_text(encoding="utf-8"),
    )
    typer.echo(out, nl=False)


@app.command()
def apply(
    patch_file: Annotated[Path, typer.Argument(help="Unified diff file")],
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
    do_apply: Annotated[bool, typer.Option("--apply", help="Actually write changes (default dry-run)")] = False,
) -> None:
    """Validate and apply a unified diff (dry-run by default)."""
    r = _resolve_root(root)
    if not patch_file.is_file():
        typer.echo(f"Error: patch file not found: {patch_file}", err=True)
        raise typer.Exit(code=2)
    diff_text = patch_file.read_text(encoding="utf-8")
    try:
        res = apply_unified_diff(r, diff_text, dry_run=not do_apply)
    except DiffError as exc:
        append_history(r, "apply", f"rejected: {exc}", exit_code=1)
        typer.echo(f"Patch rejected: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    append_history(r, "apply", f"applied={res.applied}, files={res.files_changed}")
    typer.echo(res.model_dump_json(indent=2))


@app.command()
def undo(
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
) -> None:
    """Restore the most recent hash-verified backup snapshot."""
    r = _resolve_root(root)
    res = undo_last_patch(r)
    append_history(r, "undo", res.message)
    typer.echo(res.model_dump_json(indent=2))


@app.command()
def test(
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
    timeout: Annotated[float, typer.Option("--timeout", help="Timeout in seconds")] = 30.0,
) -> None:
    """Run the repository's pytest suite in a controlled subprocess."""
    r = _resolve_root(root)
    try:
        res = run_tests(r, [sys.executable, "-m", "pytest", "-q"], timeout_s=timeout)
    except CommandValidationError as exc:
        typer.echo(f"Command rejected: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    append_history(r, "test", f"exit={res.exit_code}, failures={len(res.failures)}", exit_code=res.exit_code)
    typer.echo(res.output)
    if res.exit_code != 0:
        raise typer.Exit(code=res.exit_code if res.exit_code > 0 else 1)


@app.command()
def fix(
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
    do_apply: Annotated[bool, typer.Option("--apply", help="Apply patches (default dry-run)")] = False,
    allow_test_edits: Annotated[bool, typer.Option("--allow-test-edits", help="Allow editing test files")] = False,
    max_iters: Annotated[int, typer.Option("--max-iters", help="Max repair iterations")] = 3,
    timeout: Annotated[float, typer.Option("--timeout", help="Test timeout seconds")] = 30.0,
) -> None:
    """Run repair loop using scripted heuristics (dry-run by default)."""
    r = _resolve_root(root)
    res = run_repair_loop(
        r,
        test_command=[sys.executable, "-m", "pytest", "-q"],
        apply=do_apply,
        allow_test_edits=allow_test_edits,
        max_iters=max_iters,
        timeout_s=timeout,
    )
    append_history(
        r,
        "fix",
        f"fixed={res.fixed}, applied={res.applied}, reason={res.stop_reason}",
        exit_code=0 if res.fixed else 1,
    )
    typer.echo(res.model_dump_json(indent=2))
    if do_apply and not res.fixed:
        raise typer.Exit(code=1)


@app.command("explain-diff")
def explain_diff_cmd(
    patch_file: Annotated[Path, typer.Argument(help="Unified diff file")],
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
) -> None:
    """Summarize files, functions touched, line counts, and risk flags in a diff."""
    r = _resolve_root(root)
    if not patch_file.is_file():
        typer.echo(f"Error: patch file not found: {patch_file}", err=True)
        raise typer.Exit(code=2)
    try:
        diff_text = patch_file.read_text(encoding="utf-8")
        validate_repair_patch(diff_text, allow_test_edits=True)
        exp = explain_diff(r, diff_text)
    except (DiffError, UnsafePatchError) as exc:
        typer.echo(f"Invalid diff: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(exp.model_dump_json(indent=2))


@app.command()
def history(
    root: Annotated[Path, typer.Option("--root", "-r", help="Repository root")] = Path("."),
    limit: Annotated[int, typer.Option("--limit", "-n", help="Max entries")] = 20,
) -> None:
    """Show recent redacted session history entries."""
    r = _resolve_root(root)
    entries = read_history(r, limit=limit)
    typer.echo(json.dumps([e.model_dump() for e in entries], indent=2))


@app.command()
def bench(
    split: Annotated[str, typer.Option("--split", help="dev | test | controls | all")] = "all",
    seed: Annotated[int, typer.Option("--seed", help="Deterministic RNG seed")] = 20261230,
) -> None:
    """Run the synthetic benchmark (scripted heuristics, no LLM)."""
    from aicli.benchmark import run_benchmark_suite

    report = run_benchmark_suite(split=split, seed=seed)
    typer.echo(report.model_dump_json(indent=2))
