"""Controlled subprocess test runner with scrubbed environment and process-tree kill."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from pydantic import BaseModel, Field

from aicli.secrets import redact_secrets

ENV_ALLOWLIST: frozenset[str] = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "PATHEXT",
        "LANG",
        "LC_ALL",
        "PYTHONIOENCODING",
        "VIRTUAL_ENV",
        "USERPROFILE",
        "HOME",
    }
)

_SHELL_META_RE = re.compile(r"[;&|`$><\n\r]")
_DISALLOWED_EXECUTABLES: frozenset[str] = frozenset(
    {"sh", "bash", "zsh", "dash", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}
)

_FAILED_ID_RE = re.compile(r"^FAILED\s+([^\s]+)(?:\s+-\s+(.*))?$")
_PYTEST_TRACE_RE = re.compile(r"^([^\s:]+\.py):(\d+):\s*(.*)$")
_PYTEST_ERROR_LINE_RE = re.compile(r"^E\s+(.+)$")


class CommandValidationError(ValueError):
    """Raised when a test command fails safety validation."""


class PytestFailure(BaseModel):
    """Parsed pytest failure record."""

    test_id: str
    message: str = ""
    file_path: str = ""
    line_no: int | None = None
    assertion_lines: list[str] = Field(default_factory=list)


class RunResult(BaseModel):
    """Result of running a test command in a controlled subprocess."""

    command: list[str]
    exit_code: int
    duration_s: float
    timed_out: bool = False
    truncated: bool = False
    output: str
    failures: list[PytestFailure] = Field(default_factory=list)


def validate_test_command(argv: list[str]) -> list[str]:
    """Validate that argv is a safe argument list without shell metacharacters."""
    if not argv or not isinstance(argv, list):
        raise CommandValidationError("Test command must be a non-empty list of arguments")
    exe_name = Path(argv[0]).name.lower()
    if exe_name in _DISALLOWED_EXECUTABLES:
        raise CommandValidationError(f"Shell executable rejected: {argv[0]}")
    for arg in argv:
        if not isinstance(arg, str) or not arg:
            raise CommandValidationError("Command arguments must be non-empty strings")
        if "\x00" in arg:
            raise CommandValidationError("Null byte in command argument")
        if _SHELL_META_RE.search(arg):
            raise CommandValidationError(f"Shell metacharacter rejected in argument: {arg!r}")
    if "python" in exe_name and any(a in ("-c", "--command") for a in argv[1:]):
        raise CommandValidationError("Inline python -c execution rejected in test command")
    return list(argv)


def build_scrubbed_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal allowlisted environment without user secrets."""
    env: dict[str, str] = {}
    for key in ENV_ALLOWLIST:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_env:
        for k, v in extra_env.items():
            if k in ENV_ALLOWLIST:
                env[k] = v
    return env


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a process and all its children (Windows taskkill /F /T)."""
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def parse_pytest_failures(output: str) -> list[PytestFailure]:
    """Parse pytest output for failing test IDs, assertion lines, and file:line locations."""
    failures_by_id: dict[str, PytestFailure] = {}
    current_test: str | None = None
    lines = output.splitlines()

    for line in lines:
        stripped = line.strip()
        # Section header: ____ test_name ____
        if stripped.startswith("_") and stripped.endswith("_") and len(stripped) > 6:
            inner = stripped.strip("_ ").strip()
            if inner and " " not in inner:
                current_test = inner
                if current_test not in failures_by_id:
                    failures_by_id[current_test] = PytestFailure(test_id=current_test)
            continue

        if current_test is not None:
            err_m = _PYTEST_ERROR_LINE_RE.match(line)
            if err_m:
                failures_by_id[current_test].assertion_lines.append(err_m.group(1).strip())
                continue
            tr_m = _PYTEST_TRACE_RE.match(stripped)
            if tr_m:
                failures_by_id[current_test].file_path = tr_m.group(1)
                failures_by_id[current_test].line_no = int(tr_m.group(2))
                if tr_m.group(3):
                    failures_by_id[current_test].message = tr_m.group(3)
                continue

        fail_m = _FAILED_ID_RE.match(stripped)
        if fail_m:
            tid = fail_m.group(1)
            msg = (fail_m.group(2) or "").strip()
            short_name = tid.split("::")[-1]
            # Merge with section header entry if present
            existing = failures_by_id.pop(short_name, None)
            if existing is not None:
                existing.test_id = tid
                if msg and not existing.message:
                    existing.message = msg
                failures_by_id[tid] = existing
            else:
                failures_by_id[tid] = PytestFailure(test_id=tid, message=msg)

    return list(failures_by_id.values())


def run_tests(
    root: Path,
    command: list[str] | None = None,
    *,
    timeout_s: float = 30.0,
    max_output_bytes: int = 64_000,
) -> RunResult:
    """Run the project's test command with shell=False, scrubbed env, timeout, and output cap."""
    cmd = validate_test_command(command or [sys.executable, "-m", "pytest", "-q"])
    env = build_scrubbed_env()
    start = time.monotonic()

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    proc = subprocess.Popen(
        cmd,
        cwd=str(root.resolve()),
        env=env,
        shell=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )

    timed_out = False
    try:
        raw_out, _ = proc.communicate(timeout=timeout_s)
        exit_code = proc.returncode if proc.returncode is not None else 1
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_tree(proc)
        raw_out = b"[aicli] Test process timed out and was terminated."
        exit_code = -1

    duration_s = round(time.monotonic() - start, 4)
    full_redacted = redact_secrets(raw_out.decode("utf-8", errors="replace"))
    failures = parse_pytest_failures(full_redacted)
    truncated = len(raw_out) > max_output_bytes
    if truncated:
        raw_out = raw_out[:max_output_bytes]
    decoded = redact_secrets(raw_out.decode("utf-8", errors="replace"))
    if truncated:
        decoded += "\n...[OUTPUT TRUNCATED]"

    return RunResult(
        command=cmd,
        exit_code=exit_code,
        duration_s=duration_s,
        timed_out=timed_out,
        truncated=truncated,
        output=decoded,
        failures=failures,
    )
