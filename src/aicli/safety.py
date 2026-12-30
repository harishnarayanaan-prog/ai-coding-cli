"""Repair-loop safety policies: test-file protection, anti-cheating, and hash verification."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath

from aicli.diff_engine import DiffError, parse_unified_diff
from aicli.repo import RepoScan

_SKIP_MARKER_RE = re.compile(
    r"(pytest\.mark\.(skip|xfail)|pytest\.(skip|xfail)\(|unittest\.skip|@skip)"
)
_ASSERT_TRUE_RE = re.compile(r"^\s*assert\s+True\b")
_HARDCODE_IF_RE = re.compile(r"^\s*if\s+[A-Za-z_][A-Za-z0-9_]*\s*==\s*(-?\d+|['\"][^'\"]+['\"])\s*:")
_RETURN_LIT_RE = re.compile(r"^\s*return\s+(-?\d+|['\"][^'\"]*['\"]|True|False)\s*$")


class UnsafePatchError(DiffError):
    """Raised when a proposed repair patch violates safety or anti-cheating rules."""


def is_test_file(rel_path: str) -> bool:
    """Return True if rel_path is a test file."""
    norm = rel_path.replace("\\", "/")
    p = PurePosixPath(norm)
    name = p.name.lower()
    parts = [part.lower() for part in p.parts]
    if "tests" in parts or "test" in parts:
        return True
    return name.startswith("test_") or name.endswith("_test.py")


def validate_repair_patch(
    diff_text: str,
    *,
    allow_test_edits: bool = False,
) -> None:
    """Reject patches that edit tests, weaken assertions, add skip/xfail, or hard-code inputs."""
    patches = parse_unified_diff(diff_text)
    for fp in patches:
        rel = fp.old_path if fp.is_deleted_file else fp.new_path
        if not allow_test_edits and is_test_file(rel):
            raise UnsafePatchError(f"Editing test file is forbidden without --allow-test-edits: {rel}")

        for hunk in fp.hunks:
            added_lines: list[str] = []
            removed_lines: list[str] = []
            for hline in hunk.lines:
                if hline.startswith("+"):
                    added_lines.append(hline[1:])
                elif hline.startswith("-"):
                    removed_lines.append(hline[1:])

            for line in added_lines:
                if _SKIP_MARKER_RE.search(line):
                    raise UnsafePatchError(f"Adding skip/xfail marker is forbidden: {line.strip()}")
                if _ASSERT_TRUE_RE.match(line):
                    raise UnsafePatchError("Adding 'assert True' is forbidden")

            # Reject deleting test functions or assertions without replacement
            removed_asserts = sum(1 for ln in removed_lines if ln.lstrip().startswith("assert "))
            added_asserts = sum(1 for ln in added_lines if ln.lstrip().startswith("assert "))
            if removed_asserts > added_asserts and is_test_file(rel):
                raise UnsafePatchError("Deleting or weakening test assertions is forbidden")
            if any(ln.lstrip().startswith("def test_") for ln in removed_lines):
                if not any(ln.lstrip().startswith("def test_") for ln in added_lines):
                    raise UnsafePatchError("Deleting test functions is forbidden")

            # Reject special-casing literal test inputs (if var == <lit>: return <lit>)
            for idx, line in enumerate(added_lines):
                if _HARDCODE_IF_RE.match(line):
                    if idx + 1 < len(added_lines) and _RETURN_LIT_RE.match(added_lines[idx + 1]):
                        raise UnsafePatchError(
                            "Special-casing literal test inputs in repair patch is forbidden"
                        )


def snapshot_test_hashes(root: Path, scan: RepoScan) -> dict[str, str]:
    """Compute SHA-256 hashes of all test files in the repository."""
    hashes: dict[str, str] = {}
    root_resolved = root.resolve()
    for fmeta in scan.files:
        if is_test_file(fmeta.rel_path):
            fpath = root_resolved / fmeta.rel_path
            if fpath.is_file():
                hashes[fmeta.rel_path] = hashlib.sha256(fpath.read_bytes()).hexdigest()
    return hashes


def verify_test_hashes_unchanged(root: Path, before: dict[str, str]) -> None:
    """Raise UnsafePatchError if any test file was modified or deleted."""
    root_resolved = root.resolve()
    for rel, expected_hash in before.items():
        fpath = root_resolved / rel
        if not fpath.is_file():
            raise UnsafePatchError(f"Test file was deleted during repair: {rel}")
        actual = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if actual != expected_hash:
            raise UnsafePatchError(f"Test file was modified during repair: {rel}")
