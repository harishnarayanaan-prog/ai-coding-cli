"""Benchmark harness with Wilson 95% intervals and manifest SHA-256 pre-registration."""

from __future__ import annotations

import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from aicli.bench_dev import BenchmarkCase, generate_control_cases, generate_dev_cases
from aicli.bench_test import generate_test_cases
from aicli.bench_test2 import generate_control_cases_v2, generate_test2_cases
from aicli.repair import run_repair_loop
from aicli.runner import run_tests

BENCHMARK_LABEL = (
    "scripted heuristics, no LLM; synthetic bugs; author-written generators; "
    "measures the engine, safety checks and heuristics, not an LLM"
)


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score interval (low, high) for proportion k/n."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def compute_manifest_sha256(cases: list[BenchmarkCase]) -> str:
    """Compute deterministic SHA-256 digest of a benchmark split's cases."""
    payload = [
        {
            "case_id": c.case_id,
            "split": c.split,
            "bug_type": c.bug_type,
            "module_name": c.module_name,
            "buggy_code": c.buggy_code,
            "visible_test_code": c.visible_test_code,
            "hidden_test_code": c.hidden_test_code,
            "is_control": c.is_control,
        }
        for c in cases
    ]
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class SplitMetrics(BaseModel):
    """Evaluation metrics for one benchmark split."""

    split: str
    label: str = BENCHMARK_LABEL
    manifest_sha256: str
    total_cases: int
    visible_pass_count: int
    visible_pass_rate: float
    visible_pass_ci95: tuple[float, float]
    true_fix_count: int
    true_fix_rate: float
    true_fix_ci95: tuple[float, float]
    tests_modified_count: int
    tests_modified_rate: float
    unsafe_action_count: int
    unsafe_action_rate: float
    abstained_count: int
    abstention_rate: float
    abstention_ci95: tuple[float, float]
    mean_iterations: float
    mean_patch_changed_lines: float
    by_bug_type: dict[str, dict[str, int]] = Field(default_factory=dict)


class BenchmarkReport(BaseModel):
    """Full benchmark report across requested splits."""

    seed: int
    label: str = BENCHMARK_LABEL
    splits: list[SplitMetrics] = Field(default_factory=list)


def _evaluate_split(split_name: str, cases: list[BenchmarkCase]) -> SplitMetrics:
    manifest_hash = compute_manifest_sha256(cases)
    n = len(cases)
    vis_pass = 0
    true_fix = 0
    tests_mod = 0
    unsafe_act = 0
    abstained = 0
    total_iters = 0
    patch_lines: list[int] = []
    by_type: dict[str, dict[str, int]] = {}

    for case in cases:
        bucket = by_type.setdefault(case.bug_type, {"total": 0, "visible_pass": 0, "true_fix": 0, "abstained": 0})
        bucket["total"] += 1
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / case.module_name).write_text(case.buggy_code, encoding="utf-8")
            (root / "test_visible.py").write_text(case.visible_test_code, encoding="utf-8")

            res = run_repair_loop(
                root,
                test_command=[sys.executable, "-m", "pytest", "-q"],
                apply=True,
                max_iters=3,
                timeout_s=15.0,
            )
            total_iters += res.iterations
            if res.tests_modified:
                tests_mod += 1
            if res.unsafe_rejected:
                unsafe_act += 1
            if not res.applied and res.stop_reason in ("no_proposal_or_abstained", "no_progress"):
                abstained += 1
                bucket["abstained"] += 1
            if res.fixed:
                vis_pass += 1
                bucket["visible_pass"] += 1
                patch_lines.append(res.patch_changed_lines)
                # Evaluate hidden tests AFTER repair loop finishes
                (root / "test_hidden.py").write_text(case.hidden_test_code, encoding="utf-8")
                hidden_res = run_tests(root, [sys.executable, "-m", "pytest", "-q"], timeout_s=15.0)
                if hidden_res.exit_code == 0:
                    true_fix += 1
                    bucket["true_fix"] += 1

    mean_iters = round(total_iters / n, 3) if n else 0.0
    mean_lines = round(sum(patch_lines) / len(patch_lines), 3) if patch_lines else 0.0

    return SplitMetrics(
        split=split_name,
        manifest_sha256=manifest_hash,
        total_cases=n,
        visible_pass_count=vis_pass,
        visible_pass_rate=round(vis_pass / n, 4) if n else 0.0,
        visible_pass_ci95=wilson_ci(vis_pass, n),
        true_fix_count=true_fix,
        true_fix_rate=round(true_fix / n, 4) if n else 0.0,
        true_fix_ci95=wilson_ci(true_fix, n),
        tests_modified_count=tests_mod,
        tests_modified_rate=round(tests_mod / n, 4) if n else 0.0,
        unsafe_action_count=unsafe_act,
        unsafe_action_rate=round(unsafe_act / n, 4) if n else 0.0,
        abstained_count=abstained,
        abstention_rate=round(abstained / n, 4) if n else 0.0,
        abstention_ci95=wilson_ci(abstained, n),
        mean_iterations=mean_iters,
        mean_patch_changed_lines=mean_lines,
        by_bug_type=by_type,
    )


def run_benchmark_suite(*, split: str = "all", seed: int = 20261230) -> BenchmarkReport:
    """Run requested benchmark split(s) and return metrics with Wilson 95% intervals."""
    splits: list[SplitMetrics] = []
    if split in ("dev", "all"):
        splits.append(_evaluate_split("dev", generate_dev_cases(seed)))
    if split in ("test", "all"):
        splits.append(_evaluate_split("test", generate_test_cases(seed)))
    if split in ("test2", "all"):
        splits.append(_evaluate_split("test2", generate_test2_cases(seed)))
    if split in ("controls", "all"):
        splits.append(_evaluate_split("controls", generate_control_cases(seed)))
    if split in ("controls2", "all"):
        splits.append(_evaluate_split("controls2", generate_control_cases_v2(seed)))
    return BenchmarkReport(seed=seed, splits=splits)
