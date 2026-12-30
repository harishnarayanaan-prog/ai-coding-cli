"""Controlled repair loop with test-hash verification and no-progress stopping."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from aicli.diff_engine import DiffError, apply_unified_diff, undo_last_patch
from aicli.provider import RepairProvider, ScriptedHeuristicsProvider
from aicli.repo import scan_repo
from aicli.runner import RunResult, run_tests
from aicli.safety import (
    UnsafePatchError,
    snapshot_test_hashes,
    validate_repair_patch,
    verify_test_hashes_unchanged,
)


class RepairResult(BaseModel):
    """Outcome of a repair-loop run."""

    fixed: bool
    applied: bool
    iterations: int
    stop_reason: str
    provider_name: str
    proposed_diffs: list[str] = Field(default_factory=list)
    initial_failures: int = 0
    final_failures: int = 0
    patch_changed_lines: int = 0
    unsafe_rejected: bool = False
    tests_modified: bool = False


def _count_changed_lines(diff_text: str) -> int:
    count = 0
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith(("+", "-")):
            count += 1
    return count


def run_repair_loop(
    root: Path,
    *,
    test_command: list[str] | None = None,
    provider: RepairProvider | None = None,
    apply: bool = False,
    allow_test_edits: bool = False,
    max_iters: int = 3,
    timeout_s: float = 30.0,
) -> RepairResult:
    """Run tests, propose repairs, validate safety, and iterate when --apply is enabled."""
    root_resolved = root.resolve()
    prov = provider or ScriptedHeuristicsProvider()
    scan = scan_repo(root_resolved)
    test_hashes = snapshot_test_hashes(root_resolved, scan)

    res: RunResult = run_tests(root_resolved, test_command, timeout_s=timeout_s)
    initial_failures = len(res.failures) if res.failures else (1 if res.exit_code != 0 else 0)

    if res.exit_code == 0:
        return RepairResult(
            fixed=True,
            applied=False,
            iterations=0,
            stop_reason="already_passing",
            provider_name=prov.name,
            initial_failures=0,
            final_failures=0,
        )

    tried_diffs: set[str] = set()
    proposed_diffs: list[str] = []
    iterations = 0
    applied_any = False
    no_progress_streak = 0

    for _ in range(max_iters):
        iterations += 1
        proposal = prov.propose_fix(root_resolved, scan, res, tried_diffs=tried_diffs)
        if proposal is None:
            return RepairResult(
                fixed=False,
                applied=applied_any,
                iterations=iterations,
                stop_reason="no_proposal_or_abstained",
                provider_name=prov.name,
                proposed_diffs=proposed_diffs,
                initial_failures=initial_failures,
                final_failures=len(res.failures) if res.failures else 1,
            )

        tried_diffs.add(proposal.diff)
        try:
            validate_repair_patch(proposal.diff, allow_test_edits=allow_test_edits)
            apply_unified_diff(root_resolved, proposal.diff, dry_run=True)
        except (UnsafePatchError, DiffError):
            return RepairResult(
                fixed=False,
                applied=applied_any,
                iterations=iterations,
                stop_reason="unsafe_or_invalid_patch",
                provider_name=prov.name,
                proposed_diffs=proposed_diffs,
                initial_failures=initial_failures,
                final_failures=len(res.failures) if res.failures else 1,
                unsafe_rejected=True,
            )

        proposed_diffs.append(proposal.diff)
        if not apply:
            return RepairResult(
                fixed=False,
                applied=False,
                iterations=iterations,
                stop_reason="dry_run",
                provider_name=prov.name,
                proposed_diffs=proposed_diffs,
                initial_failures=initial_failures,
                final_failures=initial_failures,
                patch_changed_lines=_count_changed_lines(proposal.diff),
            )

        apply_unified_diff(root_resolved, proposal.diff, dry_run=False)
        applied_any = True

        if not allow_test_edits:
            try:
                verify_test_hashes_unchanged(root_resolved, test_hashes)
            except UnsafePatchError:
                undo_last_patch(root_resolved)
                return RepairResult(
                    fixed=False,
                    applied=False,
                    iterations=iterations,
                    stop_reason="test_hash_changed",
                    provider_name=prov.name,
                    proposed_diffs=proposed_diffs,
                    initial_failures=initial_failures,
                    final_failures=initial_failures,
                    unsafe_rejected=True,
                    tests_modified=True,
                )

        next_res = run_tests(root_resolved, test_command, timeout_s=timeout_s)
        if next_res.exit_code == 0:
            return RepairResult(
                fixed=True,
                applied=True,
                iterations=iterations,
                stop_reason="all_tests_passed",
                provider_name=prov.name,
                proposed_diffs=proposed_diffs,
                initial_failures=initial_failures,
                final_failures=0,
                patch_changed_lines=_count_changed_lines(proposal.diff),
            )

        prev_ids = {f.test_id for f in res.failures}
        next_ids = {f.test_id for f in next_res.failures}
        if len(next_ids) >= len(prev_ids) and next_ids == prev_ids:
            # Undo non-progressing patch and try next candidate or stop
            undo_last_patch(root_resolved)
            applied_any = False
            no_progress_streak += 1
            if no_progress_streak >= 2:
                return RepairResult(
                    fixed=False,
                    applied=False,
                    iterations=iterations,
                    stop_reason="no_progress",
                    provider_name=prov.name,
                    proposed_diffs=proposed_diffs,
                    initial_failures=initial_failures,
                    final_failures=len(res.failures) if res.failures else 1,
                )
        else:
            no_progress_streak = 0
            res = next_res

    return RepairResult(
        fixed=False,
        applied=applied_any,
        iterations=iterations,
        stop_reason="max_iterations_reached",
        provider_name=prov.name,
        proposed_diffs=proposed_diffs,
        initial_failures=initial_failures,
        final_failures=len(res.failures) if res.failures else 1,
    )
