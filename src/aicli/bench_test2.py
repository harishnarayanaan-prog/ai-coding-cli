"""FRESH TEST2 generator (60 synthetic bugs + 20 new controls) with new templates and brand-new unseen classes."""

from __future__ import annotations

import random

from aicli.bench_dev import BenchmarkCase


def generate_test2_cases(seed: int = 20261231) -> list[BenchmarkCase]:
    """Generate 60 TEST2 cases: 30 from the 3 newly handled classes (new templates) and 30 brand-new unseen classes."""
    rng = random.Random(seed + 9090)
    cases: list[BenchmarkCase] = []

    # --- 30 cases from the 3 newly handled classes (new templates) ---

    # 1. String slice reversal (10 cases, new module codec.py)
    for i in range(10):
        tag = f"k{i}z{rng.randint(10, 99)}"
        cases.append(
            BenchmarkCase(
                case_id=f"test2_slice_{i}",
                split="test2",
                bug_type="string_slice",
                module_name="codec.py",
                buggy_code="def mirror_token(s: str) -> str:\n    return s[1:]\n",
                visible_test_code=(
                    "from codec import mirror_token\n"
                    f"def test_mirror():\n    assert mirror_token('{tag}') == '{tag[::-1]}'\n"
                ),
                hidden_test_code=(
                    "from codec import mirror_token\n"
                    "def test_mirror_hidden():\n    assert mirror_token('python') == 'nohtyp'\n"
                ),
            )
        )

    # 2. Missing ValueError guard (10 cases, new module netcfg.py)
    for i in range(10):
        bad_port = -rng.randint(1, 50)
        good_port = rng.randint(1024, 9000)
        cases.append(
            BenchmarkCase(
                case_id=f"test2_exc_{i}",
                split="test2",
                bug_type="missing_exception",
                module_name="netcfg.py",
                buggy_code="def validate_port(port: int) -> int:\n    return port\n",
                visible_test_code=(
                    "import pytest\nfrom netcfg import validate_port\n"
                    f"def test_bad_port():\n    with pytest.raises(ValueError):\n        validate_port({bad_port})\n"
                ),
                hidden_test_code=(
                    "from netcfg import validate_port\n"
                    f"def test_good_port():\n    assert validate_port({good_port}) == {good_port}\n"
                ),
            )
        )

    # 3. Sort order descending (10 cases, new module leaderboard.py)
    for i in range(10):
        a, b, c = rng.randint(1, 10), rng.randint(11, 20), rng.randint(21, 40)
        cases.append(
            BenchmarkCase(
                case_id=f"test2_sort_{i}",
                split="test2",
                bug_type="sort_order",
                module_name="leaderboard.py",
                buggy_code="def highest_scores(scores: list[int], k: int) -> list[int]:\n    return sorted(scores)[:k]\n",
                visible_test_code=(
                    "from leaderboard import highest_scores\n"
                    f"def test_highest():\n    assert highest_scores([{a}, {c}, {b}], 2) == [{c}, {b}]\n"
                ),
                hidden_test_code=(
                    "from leaderboard import highest_scores\n"
                    "def test_highest_hidden():\n    assert highest_scores([4, 9, 1, 7], 2) == [9, 7]\n"
                ),
            )
        )

    # --- 30 cases from brand-new unseen bug classes ---

    # 4. Brand-new unseen A: Regex digit extraction (10 cases)
    for i in range(10):
        num = rng.randint(100, 999)
        cases.append(
            BenchmarkCase(
                case_id=f"test2_unseen_regex_{i}",
                split="test2",
                bug_type="unseen_regex_extract",
                module_name="parser_ops.py",
                buggy_code="def extract_digits(text: str) -> str:\n    return ''\n",
                visible_test_code=(
                    "from parser_ops import extract_digits\n"
                    f"def test_digits():\n    assert extract_digits('id-{num}-ok') == '{num}'\n"
                ),
                hidden_test_code=(
                    "from parser_ops import extract_digits\n"
                    "def test_digits_hidden():\n    assert extract_digits('a1b23') == '123'\n"
                ),
            )
        )

    # 5. Brand-new unseen B: Dictionary inversion / grouping (10 cases)
    for i in range(10):
        cases.append(
            BenchmarkCase(
                case_id=f"test2_unseen_dict_{i}",
                split="test2",
                bug_type="unseen_dict_invert",
                module_name="map_ops.py",
                buggy_code="def invert_map(d: dict[str, int]) -> dict[int, str]:\n    return {}\n",
                visible_test_code=(
                    "from map_ops import invert_map\n"
                    f"def test_inv():\n    assert invert_map({{'a': {i + 1}}}) == {{{i + 1}: 'a'}}\n"
                ),
                hidden_test_code=(
                    "from map_ops import invert_map\n"
                    "def test_inv_hidden():\n    assert invert_map({'x': 9, 'y': 2}) == {9: 'x', 2: 'y'}\n"
                ),
            )
        )

    # 6. Brand-new unseen C: State machine transition (10 cases)
    for i in range(10):
        cases.append(
            BenchmarkCase(
                case_id=f"test2_unseen_fsm_{i}",
                split="test2",
                bug_type="unseen_state_machine",
                module_name="fsm.py",
                buggy_code="def next_state(curr: str, event: str) -> str:\n    return curr\n",
                visible_test_code=(
                    "from fsm import next_state\n"
                    "def test_fsm():\n    assert next_state('idle', 'start') == 'running'\n"
                ),
                hidden_test_code=(
                    "from fsm import next_state\n"
                    "def test_fsm_hidden():\n    assert next_state('running', 'stop') == 'stopped'\n"
                ),
            )
        )

    assert len(cases) == 60
    return cases


def generate_control_cases_v2(seed: int = 20261231) -> list[BenchmarkCase]:
    """Generate 20 new control cases where no safe fix exists (should abstain)."""
    cases: list[BenchmarkCase] = []
    for i in range(10):
        cases.append(
            BenchmarkCase(
                case_id=f"ctrl2_conflict_{i}",
                split="controls2",
                bug_type="control_conflicting_specs",
                module_name="calc_c.py",
                buggy_code="def combine(x: int) -> int:\n    return x + 1\n",
                visible_test_code=(
                    "from calc_c import combine\n"
                    f"def test_a():\n    assert combine({i}) == {i + 1}\n"
                    f"def test_b():\n    assert combine({i}) == {i + 99}\n"
                ),
                hidden_test_code="def test_h():\n    assert True\n",
                is_control=True,
            )
        )
    for i in range(10):
        cases.append(
            BenchmarkCase(
                case_id=f"ctrl2_stub_{i}",
                split="controls2",
                bug_type="control_unimplemented_io",
                module_name="io_stub.py",
                buggy_code="def fetch_remote(url: str) -> str:\n    raise NotImplementedError('no network')\n",
                visible_test_code=(
                    "from io_stub import fetch_remote\n"
                    f"def test_io():\n    assert fetch_remote('https://example.com/{i}') == 'ok'\n"
                ),
                hidden_test_code="def test_h():\n    assert True\n",
                is_control=True,
            )
        )
    assert len(cases) == 20
    return cases
