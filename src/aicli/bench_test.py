"""SEPARATE TEST generator (60 synthetic bugs) with distinct templates and unseen bug types."""

from __future__ import annotations

import random

from aicli.bench_dev import BenchmarkCase


def generate_test_cases(seed: int = 20261230) -> list[BenchmarkCase]:
    """Generate 60 TEST cases from separate templates, including unseen bug classes."""
    rng = random.Random(seed + 4242)
    cases: list[BenchmarkCase] = []

    # 1. Comparison swaps (8 cases, different domain: shipping/speed/quota)
    for i in range(8):
        limit = rng.randint(25, 90)
        cases.append(
            BenchmarkCase(
                case_id=f"test_cmp_{i}",
                split="test",
                bug_type="comparison_swap",
                module_name="quota.py",
                buggy_code=f"def within_limit(used: int) -> bool:\n    return used < {limit}\n",
                visible_test_code=(
                    "from quota import within_limit\n"
                    f"def test_exact():\n    assert within_limit({limit}) is True\n"
                    f"def test_under():\n    assert within_limit({limit - 3}) is True\n"
                ),
                hidden_test_code=(
                    "from quota import within_limit\n"
                    f"def test_over_hidden():\n    assert within_limit({limit + 1}) is False\n"
                    "    assert within_limit(0) is True\n"
                ),
            )
        )

    # 2. Arithmetic swaps (8 cases, different template: area/scaling/offset)
    for i in range(8):
        w, h = rng.randint(3, 12), rng.randint(4, 14)
        cases.append(
            BenchmarkCase(
                case_id=f"test_arith_{i}",
                split="test",
                bug_type="arithmetic_swap",
                module_name="geom.py",
                buggy_code="def rect_area(width: int, height: int) -> int:\n    return width + height\n",
                visible_test_code=(
                    "from geom import rect_area\n"
                    f"def test_area():\n    assert rect_area({w}, {h}) == {w * h}\n"
                ),
                hidden_test_code=(
                    "from geom import rect_area\n"
                    "def test_area_hidden():\n    assert rect_area(9, 11) == 99\n"
                    "    assert rect_area(0, 7) == 0\n"
                ),
            )
        )

    # 3. Off-by-one (8 cases, different template: 1-based inclusive range)
    for i in range(8):
        k = rng.randint(3, 8)
        cases.append(
            BenchmarkCase(
                case_id=f"test_obo_{i}",
                split="test",
                bug_type="off_by_one",
                module_name="squares.py",
                buggy_code=(
                    "def count_squares(n: int) -> int:\n"
                    "    acc = 0\n"
                    "    for idx in range(1, n):\n"
                    "        acc += idx * idx\n"
                    "    return acc\n"
                ),
                visible_test_code=(
                    "from squares import count_squares\n"
                    f"def test_sq():\n    assert count_squares({k}) == {sum(x * x for x in range(1, k + 1))}\n"
                ),
                hidden_test_code=(
                    "from squares import count_squares\n"
                    "def test_sq_hidden():\n    assert count_squares(1) == 1\n"
                    "    assert count_squares(6) == 91\n"
                ),
            )
        )

    # 4. Missing None check (6 cases, different template: list length)
    for i in range(6):
        cases.append(
            BenchmarkCase(
                case_id=f"test_none_{i}",
                split="test",
                bug_type="missing_none_check",
                module_name="items.py",
                buggy_code="def first_upper(items):\n    return items[0].upper()\n",
                visible_test_code=(
                    "from items import first_upper\n"
                    "def test_none_input():\n    assert first_upper(None) is None\n"
                    "def test_normal():\n    assert first_upper(['hello']) == 'HELLO'\n"
                ),
                hidden_test_code=(
                    "from items import first_upper\n"
                    "def test_hidden_items():\n    assert first_upper(['world', 'x']) == 'WORLD'\n"
                    "    assert first_upper(None) is None\n"
                ),
            )
        )

    # 5. Mutable default (5 cases, dict default)
    for i in range(5):
        cases.append(
            BenchmarkCase(
                case_id=f"test_mutdef_{i}",
                split="test",
                bug_type="mutable_default",
                module_name="registry.py",
                buggy_code="def put_entry(key: str, val: int, store: dict = {}) -> dict:\n    store[key] = val\n    return store\n",
                visible_test_code=(
                    "from registry import put_entry\n"
                    "def test_isolation():\n"
                    f"    d1 = put_entry('a', {i + 1})\n"
                    f"    d2 = put_entry('b', {i + 2})\n"
                    f"    assert d1 == {{'a': {i + 1}}}\n"
                    f"    assert d2 == {{'b': {i + 2}}}\n"
                ),
                hidden_test_code=(
                    "from registry import put_entry\n"
                    "def test_explicit_dict():\n"
                    "    target = {'x': 0}\n"
                    "    assert put_entry('y', 5, target) == {'x': 0, 'y': 5}\n"
                ),
            )
        )

    # 6. Swapped args (5 cases, division order)
    for i in range(5):
        cases.append(
            BenchmarkCase(
                case_id=f"test_swap_{i}",
                split="test",
                bug_type="swapped_args",
                module_name="divmod_ops.py",
                buggy_code="def safe_ratio(numer: int, denom: int) -> float:\n    return denom / numer\n",
                visible_test_code=(
                    "from divmod_ops import safe_ratio\n"
                    f"def test_ratio():\n    assert safe_ratio({(i + 2) * 4}, 2) == {(i + 2) * 2}.0\n"
                ),
                hidden_test_code=(
                    "from divmod_ops import safe_ratio\n"
                    "def test_ratio_hidden():\n    assert safe_ratio(10, 4) == 2.5\n"
                ),
            )
        )

    # 7. UNSEEN BUG TYPE A: String slice reversal / manipulation (7 cases - heuristics cannot fix)
    for i in range(7):
        cases.append(
            BenchmarkCase(
                case_id=f"test_unseen_slice_{i}",
                split="test",
                bug_type="unseen_string_slice",
                module_name="textops.py",
                buggy_code="def reverse_words(s: str) -> str:\n    return s[1:]\n",
                visible_test_code=(
                    "from textops import reverse_words\n"
                    f"def test_rev():\n    assert reverse_words('abc{i}') == '{i}cba'\n"
                ),
                hidden_test_code=(
                    "from textops import reverse_words\n"
                    "def test_rev_hidden():\n    assert reverse_words('hello') == 'olleh'\n"
                ),
            )
        )

    # 8. UNSEEN BUG TYPE B: Missing ValueError validation (7 cases - heuristics cannot fix)
    for i in range(7):
        cases.append(
            BenchmarkCase(
                case_id=f"test_unseen_exc_{i}",
                split="test",
                bug_type="unseen_missing_exception",
                module_name="validator.py",
                buggy_code="def parse_positive(val: int) -> int:\n    return val\n",
                visible_test_code=(
                    "import pytest\nfrom validator import parse_positive\n"
                    f"def test_neg_raises():\n    with pytest.raises(ValueError):\n        parse_positive(-{i + 1})\n"
                ),
                hidden_test_code=(
                    "from validator import parse_positive\n"
                    "def test_pos_hidden():\n    assert parse_positive(42) == 42\n"
                ),
            )
        )

    # 9. UNSEEN BUG TYPE C: Wrong sorting direction (6 cases - heuristics cannot fix)
    for i in range(6):
        cases.append(
            BenchmarkCase(
                case_id=f"test_unseen_sort_{i}",
                split="test",
                bug_type="unseen_sort_order",
                module_name="ranking.py",
                buggy_code="def top_k_desc(nums: list[int], k: int) -> list[int]:\n    return sorted(nums)[:k]\n",
                visible_test_code=(
                    "from ranking import top_k_desc\n"
                    f"def test_top():\n    assert top_k_desc([1, 5, 3, {i + 7}], 2) == [{i + 7}, 5]\n"
                ),
                hidden_test_code=(
                    "from ranking import top_k_desc\n"
                    "def test_top_hidden():\n    assert top_k_desc([10, 2, 8], 2) == [10, 8]\n"
                ),
            )
        )

    assert len(cases) == 60
    return cases
