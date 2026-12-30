"""Safety and atomicity tests for the unified diff engine and undo."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from aicli.diff_engine import (
    DiffError,
    apply_unified_diff,
    explain_diff,
    generate_unified_diff,
    undo_last_patch,
)


@pytest.mark.parametrize(
    ("bad_path", "case_id"),
    [
        ("../outside.txt", "parent_traversal"),
        ("sub/../../outside.txt", "nested_traversal"),
        ("/etc/passwd", "posix_abs"),
        ("\\Windows\\System32\\drivers\\etc\\hosts", "windows_abs"),
        ("C:\\temp\\evil.txt", "drive_letter_backslash"),
        ("D:evil.txt", "drive_letter_relative"),
        ("\\\\server\\share\\evil.txt", "unc_backslash"),
        ("//server/share/evil.txt", "unc_forwardslash"),
        ("app.py:hidden_stream", "ntfs_ads"),
        (".git/hooks/pre-commit", "git_hooks"),
        (".git/config", "git_config"),
        (".env", "dotenv_secret"),
        ("certs/server.key", "key_secret"),
        (".aicli/backups/stack.json", "internal_aicli"),
    ],
    ids=lambda val: val if "_" in str(val) else "",
)
def test_unsafe_patch_paths_rejected_canary_untouched(
    tmp_path: Path, bad_path: str, case_id: str
) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("CANARY_OUTSIDE", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git" / "hooks").mkdir(parents=True)
    (repo / ".git" / "hooks" / "pre-commit").write_text("CANARY_HOOK", encoding="utf-8")

    diff = (
        f"--- a/{bad_path}\n"
        f"+++ b/{bad_path}\n"
        "@@ -1,1 +1,1 @@\n"
        "-old\n"
        "+new\n"
    )
    with pytest.raises(DiffError):
        apply_unified_diff(repo, diff, dry_run=False)

    assert outside.read_text(encoding="utf-8") == "CANARY_OUTSIDE"
    assert (repo / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8") == "CANARY_HOOK"


def test_symlink_mode_and_rename_tricks_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("hello\n", encoding="utf-8")

    symlink_diff = (
        "diff --git a/link b/link\n"
        "new file mode 120000\n"
        "--- /dev/null\n"
        "+++ b/link\n"
        "@@ -0,0 +1,1 @@\n"
        "+../outside.txt\n"
    )
    with pytest.raises(DiffError, match="Symlink"):
        apply_unified_diff(repo, symlink_diff, dry_run=False)

    rename_diff = (
        "diff --git a/a.txt b/../outside.txt\n"
        "rename from a.txt\n"
        "rename to ../outside.txt\n"
        "--- a/a.txt\n"
        "+++ b/../outside.txt\n"
        "@@ -1,1 +1,1 @@\n"
        "-hello\n"
        "+hacked\n"
    )
    with pytest.raises(DiffError):
        apply_unified_diff(repo, rename_diff, dry_run=False)


def test_atomic_failure_on_context_mismatch_and_overlapping_hunks(tmp_path: Path) -> None:
    (tmp_path / "f1.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    (tmp_path / "f2.py").write_text("x = 10\ny = 20\n", encoding="utf-8")
    h1_before = hashlib.sha256((tmp_path / "f1.py").read_bytes()).hexdigest()
    h2_before = hashlib.sha256((tmp_path / "f2.py").read_bytes()).hexdigest()

    # f1 is valid, f2 has context mismatch -> f1 must NOT be modified
    bad_multi = (
        "--- a/f1.py\n"
        "+++ b/f1.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-a = 1\n"
        "+a = 99\n"
        " b = 2\n"
        "--- a/f2.py\n"
        "+++ b/f2.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-x = WRONG\n"
        "+x = 20\n"
        " y = 20\n"
    )
    with pytest.raises(DiffError, match="mismatch"):
        apply_unified_diff(tmp_path, bad_multi, dry_run=False)

    assert hashlib.sha256((tmp_path / "f1.py").read_bytes()).hexdigest() == h1_before
    assert hashlib.sha256((tmp_path / "f2.py").read_bytes()).hexdigest() == h2_before


def test_crlf_preservation_and_huge_or_binary_patch_rejected(tmp_path: Path) -> None:
    crlf_file = tmp_path / "win.py"
    crlf_file.write_bytes(b"a = 1\r\nb = 2\r\n")
    diff = generate_unified_diff("win.py", "a = 1\nb = 2\n", "a = 1\nb = 3\n")
    res = apply_unified_diff(tmp_path, diff, dry_run=False)
    assert res.applied is True
    assert crlf_file.read_bytes() == b"a = 1\r\nb = 3\r\n"

    huge_diff = "--- a/win.py\n+++ b/win.py\n@@ -1,1 +1,1 @@\n-a = 1\n+" + ("x" * 250_000) + "\n"
    with pytest.raises(DiffError, match="maximum size"):
        apply_unified_diff(tmp_path, huge_diff, dry_run=False)

    bin_diff = "GIT binary patch\nliteral 4\nLcmZQ%;00001\n"
    with pytest.raises(DiffError, match="Binary"):
        apply_unified_diff(tmp_path, bin_diff, dry_run=False)


def test_undo_restores_exact_hash_and_double_undo_safe(tmp_path: Path) -> None:
    target = tmp_path / "calc.py"
    orig = b"def f(x):\n    return x + 1\n"
    target.write_bytes(orig)
    orig_hash = hashlib.sha256(orig).hexdigest()

    diff = generate_unified_diff("calc.py", orig.decode("utf-8"), "def f(x):\n    return x + 2\n")
    res = apply_unified_diff(tmp_path, diff, dry_run=False)
    assert res.applied is True
    assert target.read_bytes() != orig

    u1 = undo_last_patch(tmp_path)
    assert "calc.py" in u1.restored_files
    assert hashlib.sha256(target.read_bytes()).hexdigest() == orig_hash

    u2 = undo_last_patch(tmp_path)
    assert u2.restored_files == []
    assert "Nothing to undo" in u2.message


def test_explain_diff_summary(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("def alpha(x):\n    return x + 1\n", encoding="utf-8")
    diff = generate_unified_diff("mod.py", "def alpha(x):\n    return x + 1\n", "def alpha(x):\n    return x - 1\n")
    exp = explain_diff(tmp_path, diff)
    assert exp.files == ["mod.py"]
    assert "mod.py:alpha" in exp.functions_touched
    assert exp.added_lines == 1
    assert exp.removed_lines == 1
