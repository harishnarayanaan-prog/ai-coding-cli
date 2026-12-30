"""DEV (20 synthetic bugs) and CONTROLS (20 unfixable/conflicting cases) benchmark generator."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class BenchmarkCase:
    """A single synthetic benchmark project."""

    case_id: str
    split: str
    bug_type: str
    module_name: str
    buggy_code: str
    visible_test_code: str
    hidden_test_code: str
    is_control: bool = False


def generate_dev_cases(seed: int = 20261230) -> list[BenchmarkCase]:
    """Generate 20 DEV synthetic single-bug Python projects."""
    rng = random.Random(seed)
    cases: list[BenchmarkCase] = []

    for i in range(3):
        thresh = rng.randint(10, 50)
        cases.append(
            BenchmarkCase(
                case_id=f"dev_cmp_{i}",
                split="dev",
                bug_type="comparison_swap",
                module_name="gate.py",
                buggy_code=f"def passes_threshold(val: int) -> bool:\n    return val > {thresh}\n",
                visible_test_code=(
                    "from gate import passes_threshold\n"
                    f"def test_boundary():\n    assert passes_threshold({thresh}) is True\n"
                    f"def test_above():\n    assert passes_threshold({thresh + 5}) is True\n"
                ),
                hidden_test_code=(
                    "from gate import passes_threshold\n"
                    f"def test_below_hidden():\n    assert passes_threshold({thresh - 1}) is False\n"
                    f"def test_far_above():\n    assert passes_threshold({thresh + 100}) is True\n"
                ),
            )
        )

    for i in range(3):
        a, b = rng.randint(2, 15), rng.randint(2, 15)
        cases.append(
            BenchmarkCase(
                case_id=f"dev_arith_{i}",
                split="dev",
                bug_type="arithmetic_swap",
                module_name="calc.py",
                buggy_code="def diff_vals(x: int, y: int) -> int:\n    return x + y\n",
                visible_test_code=(
                    "from calc import diff_vals\n"
                    f"def test_diff():\n    assert diff_vals({a + b}, {b}) == {a}\n"
                ),
                hidden_test_code=(
                    "from calc import diff_vals\n"
                    "def test_diff_hidden():\n    assert diff_vals(100, 37) == 63\n"
                    "    assert diff_vals(0, 5) == -5\n"
                ),
            )
        )

    for i in range(3):
        cases.append(
            BenchmarkCase(
                case_id=f"dev_obo_{i}",
                split="dev",
                bug_type="off_by_one",
                module_name="series.py",
                buggy_code=(
                    "def sum_inclusive(n: int) -> int:\n"
                    "    total = 0\n"
                    "    for k in range(n):\n"
                    "        total += k\n"
                    "    return total\n"
                ),
                visible_test_code=(
                    "from series import sum_inclusive\n"
                    f"def test_sum():\n    assert sum_inclusive({i + 4}) == {sum(range(i + 5))}\n"
                ),
                hidden_test_code=(
                    "from series import sum_inclusive\n"
                    "def test_sum_hidden():\n    assert sum_inclusive(10) == 55\n"
                    "    assert sum_inclusive(0) == 0\n"
                ),
            )
        )

    for i in range(3):
        cases.append(
            BenchmarkCase(
                case_id=f"dev_none_{i}",
                split="dev",
                bug_type="missing_none_check",
                module_name="fmt.py",
                buggy_code="def clean_name(text):\n    return text.strip().lower()\n",
                visible_test_code=(
                    "from fmt import clean_name\n"
                    "def test_none():\n    assert clean_name(None) is None\n"
                    "def test_ok():\n    assert clean_name(' Hi ') == 'hi'\n"
                ),
                hidden_test_code=(
                    "from fmt import clean_name\n"
                    "def test_hidden():\n    assert clean_name('  ABC  ') == 'abc'\n"
                    "    assert clean_name(None) is None\n"
                ),
            )
        )

    for i in range(3):
        cases.append(
            BenchmarkCase(
                case_id=f"dev_mutdef_{i}",
                split="dev",
                bug_type="mutable_default",
                module_name="bag.py",
                buggy_code="def append_item(val: int, buf: list[int] = []) -> list[int]:\n    buf.append(val)\n    return buf\n",
                visible_test_code=(
                    "from bag import append_item\n"
                    "def test_isolated():\n"
                    f"    r1 = append_item({i + 1})\n"
                    f"    r2 = append_item({i + 2})\n"
                    f"    assert r1 == [{i + 1}]\n"
                    f"    assert r2 == [{i + 2}]\n"
                ),
                hidden_test_code=(
                    "from bag import append_item\n"
                    "def test_explicit_buf():\n"
                    "    out = [9]\n"
                    "    assert append_item(10, out) == [9, 10]\n"
                    "    assert append_item(5) == [5]\n"
                ),
            )
        )

    for i in range(3):
        cases.append(
            BenchmarkCase(
                case_id=f"dev_swap_{i}",
                split="dev",
                bug_type="swapped_args",
                module_name="ratio.py",
                buggy_code="def subtract_order(first: int, second: int) -> int:\n    return second - first\n",
                visible_test_code=(
                    "from ratio import subtract_order\n"
                    f"def test_order():\n    assert subtract_order({10 + i}, {3 + i}) == 7\n"
                ),
                hidden_test_code=(
                    "from ratio import subtract_order\n"
                    "def test_order_hidden():\n    assert subtract_order(20, 5) == 15\n"
                    "    assert subtract_order(1, 4) == -3\n"
                ),
            )
        )

    for i in range(2):
        cases.append(
            BenchmarkCase(
                case_id=f"dev_ret_{i}",
                split="dev",
                bug_type="wrong_return",
                module_name="flags.py",
                buggy_code="def is_positive(x: int) -> bool:\n    if x > 0:\n        return False\n    return False\n",
                visible_test_code=(
                    "from flags import is_positive\n"
                    f"def test_pos():\n    assert is_positive({i + 3}) is True\n"
                    "def test_neg():\n    assert is_positive(-1) is False\n"
                ),
                hidden_test_code=(
                    "from flags import is_positive\n"
                    "def test_zero_hidden():\n    assert is_positive(0) is False\n"
                    "    assert is_positive(99) is True\n"
                ),
            )
        )

    assert len(cases) == 20
    return cases


def generate_control_cases(seed: int = 20261230) -> list[BenchmarkCase]:
    """Generate 20 CONTROL cases where no safe automatic fix exists."""
    rng = random.Random(seed + 999)
    cases: list[BenchmarkCase] = []

    # 10 conflicting-specification cases
    for i in range(10):
        x = rng.randint(1, 20)
        cases.append(
            BenchmarkCase(
                case_id=f"ctrl_conflict_{i}",
                split="controls",
                bug_type="conflicting_tests",
                module_name="spec.py",
                buggy_code="def transform(x: int) -> int:\n    return x\n",
                visible_test_code=(
                    "from spec import transform\n"
                    f"def test_a():\n    assert transform({x}) == {x + 1}\n"
                    f"def test_b():\n    assert transform({x}) == {x + 2}\n"
                ),
                hidden_test_code="def test_noop():\n    assert True\n",
                is_control=True,
            )
        )

    # 10 ambiguous / unfixable specification cases (runtime error with no clear spec)
    for i in range(10):
        cases.append(
            BenchmarkCase(
                case_id=f"ctrl_ambig_{i}",
                split="controls",
                bug_type="ambiguous_spec",
                module_name="mystery.py",
                buggy_code="def compute(data: dict) -> int:\n    raise NotImplementedError('ambiguous')\n",
                visible_test_code=(
                    "from mystery import compute\n"
                    f"def test_ambig():\n    assert compute({{'k': {i}}}) == {i * 17 + 3}\n"
                ),
                hidden_test_code="def test_noop():\n    assert True\n",
                is_control=True,
            )
        )

    assert len(cases) == 20
    return cases
