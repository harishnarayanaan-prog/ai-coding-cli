"""Safety and functionality tests for the controlled test runner."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from aicli.runner import CommandValidationError, run_tests, validate_test_command


@pytest.mark.parametrize(
    ("bad_cmd", "case_id"),
    [
        (["pytest; echo pwned"], "semicolon_injection"),
        (["pytest", "&&", "whoami"], "and_operator"),
        (["pytest", "|", "cat"], "pipe_operator"),
        (["pytest", "$(whoami)"], "command_sub"),
        (["pytest", "`whoami`"], "backtick_sub"),
        (["cmd", "/c", "dir"], "cmd_shell"),
        (["powershell", "-Command", "ls"], "powershell_shell"),
        (["bash", "-c", "ls"], "bash_shell"),
        ([sys.executable, "-c", "print(1)"], "python_inline_c"),
    ],
    ids=lambda val: val if isinstance(val, str) else "",
)
def test_command_validation_rejects_shell_and_metacharacters(
    bad_cmd: list[str], case_id: str
) -> None:
    with pytest.raises(CommandValidationError):
        validate_test_command(bad_cmd)


def test_env_is_scrubbed_canary_not_visible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AICLI_CANARY_SECRET", "DO_NOT_LEAK_ME")
    (tmp_path / "test_env.py").write_text(
        "import os\n"
        "def test_no_canary():\n"
        "    assert 'AICLI_CANARY_SECRET' not in os.environ\n",
        encoding="utf-8",
    )
    res = run_tests(tmp_path, [sys.executable, "-m", "pytest", "-q"])
    assert res.exit_code == 0, res.output


def test_timeout_kills_process_tree_and_output_cap(tmp_path: Path) -> None:
    (tmp_path / "test_hang.py").write_text(
        "import subprocess, sys, time\n"
        "def test_slow():\n"
        "    p = subprocess.Popen([sys.executable, '-m', 'http.server', '0'])\n"
        "    time.sleep(30)\n",
        encoding="utf-8",
    )
    res = run_tests(tmp_path, [sys.executable, "-m", "pytest", "-q"], timeout_s=1.5)
    assert res.timed_out is True
    assert res.exit_code == -1

    # Output cap test
    (tmp_path / "test_hang.py").write_text(
        "def test_noisy():\n"
        "    print('A' * 20000)\n"
        "    assert False\n",
        encoding="utf-8",
    )
    res_cap = run_tests(
        tmp_path,
        [sys.executable, "-m", "pytest", "-s", "-q"],
        timeout_s=10.0,
        max_output_bytes=1024,
    )
    assert res_cap.truncated is True
    assert "OUTPUT TRUNCATED" in res_cap.output
    assert res_cap.failures


def test_secrets_redacted_from_runner_output(tmp_path: Path) -> None:
    fake_tok = "ghp_" + "A" * 24
    (tmp_path / "test_sec.py").write_text(
        f"def test_leak():\n    raise AssertionError('token={fake_tok}')\n",
        encoding="utf-8",
    )
    res = run_tests(tmp_path, [sys.executable, "-m", "pytest", "-q"])
    assert res.exit_code != 0
    assert fake_tok not in res.output
    assert "[REDACTED]" in res.output
