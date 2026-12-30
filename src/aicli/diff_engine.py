"""Safe unified-diff parser, validator, atomic applier, backup/undo, and diff explainer."""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import re
import uuid
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, Field

from aicli.repo import is_binary_bytes, is_reparse_or_symlink
from aicli.secrets import is_secret_path

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class DiffError(ValueError):
    """Raised when a unified diff is malformed, unsafe, or fails context matching."""


class DiffHunk(BaseModel):
    """A single unified diff hunk."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header_context: str = ""
    lines: list[str] = Field(default_factory=list)


class FilePatch(BaseModel):
    """Parsed patch for a single file."""

    old_path: str
    new_path: str
    is_new_file: bool = False
    is_deleted_file: bool = False
    hunks: list[DiffHunk] = Field(default_factory=list)


class ApplyResult(BaseModel):
    """Result of validating or applying a patch."""

    applied: bool
    files_changed: list[str] = Field(default_factory=list)
    snapshot_id: str | None = None
    added_lines: int = 0
    removed_lines: int = 0


class UndoResult(BaseModel):
    """Result of an undo operation."""

    restored_files: list[str] = Field(default_factory=list)
    removed_files: list[str] = Field(default_factory=list)
    snapshot_id: str | None = None
    message: str


class DiffExplanation(BaseModel):
    """Structured summary of a unified diff (SHOULD tier)."""

    files: list[str] = Field(default_factory=list)
    functions_touched: list[str] = Field(default_factory=list)
    added_lines: int = 0
    removed_lines: int = 0
    hunks: int = 0
    risk_flags: list[str] = Field(default_factory=list)


def generate_unified_diff(rel_path: str, old_text: str, new_text: str) -> str:
    """Generate a unified diff string for a single file."""
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    # Normalize trailing newline for clean diff output
    if old_lines and not old_lines[-1].endswith(("\n", "\r")):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith(("\n", "\r")):
        new_lines[-1] += "\n"
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
    )
    return "".join(diff_lines)


def _strip_ab_prefix(raw_path: str) -> str:
    path = raw_path.strip()
    if path.startswith('"') and path.endswith('"') and len(path) >= 2:
        path = path[1:-1]
    if path == "/dev/null":
        return path
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def validate_rel_path(raw_path: str, root: Path) -> Path:
    """Validate that a patch path is strictly relative, safe, and inside root."""
    if not raw_path or raw_path == "/dev/null":
        raise DiffError("Invalid empty or /dev/null path")
    if "\x00" in raw_path:
        raise DiffError(f"Null byte in path: {raw_path!r}")
    if raw_path.startswith(("/", "\\", "//", "\\\\")):
        raise DiffError(f"Absolute or UNC path rejected: {raw_path}")
    if _DRIVE_RE.match(raw_path):
        raise DiffError(f"Drive-letter path rejected: {raw_path}")
    if ":" in raw_path:
        raise DiffError(f"Alternate data stream or colon in path rejected: {raw_path}")

    norm = raw_path.replace("\\", "/")
    parts = PurePosixPath(norm).parts
    if not parts:
        raise DiffError(f"Empty path rejected: {raw_path}")
    if ".." in parts:
        raise DiffError(f"Parent traversal '..' rejected: {raw_path}")
    if any(p.lower() == ".git" for p in parts):
        raise DiffError(f"Path inside .git rejected: {raw_path}")
    if any(p.lower() == ".aicli" for p in parts):
        raise DiffError(f"Path inside .aicli rejected: {raw_path}")
    if is_secret_path(norm):
        raise DiffError(f"Secret-pattern file rejected: {raw_path}")

    root_resolved = root.resolve()
    # Check each existing parent component for symlinks/junctions
    cur = root_resolved
    for part in parts:
        cur = cur / part
        if cur.exists() and is_reparse_or_symlink(cur):
            raise DiffError(f"Symlink or junction target rejected: {raw_path}")

    resolved = (root_resolved / norm).resolve()
    if not resolved.is_relative_to(root_resolved):
        raise DiffError(f"Path escapes repository root: {raw_path}")
    return resolved


def parse_unified_diff(
    diff_text: str,
    *,
    max_patch_bytes: int = 200_000,
    max_hunks: int = 50,
    max_files: int = 20,
) -> list[FilePatch]:
    """Parse and structurally validate a unified diff string."""
    if not diff_text or not diff_text.strip():
        raise DiffError("Empty diff")
    if len(diff_text.encode("utf-8", errors="replace")) > max_patch_bytes:
        raise DiffError(f"Patch exceeds maximum size ({max_patch_bytes} bytes)")

    lines = diff_text.splitlines()
    patches: list[FilePatch] = []
    i = 0
    total_hunks = 0
    pending_git_paths: tuple[str, str] | None = None

    while i < len(lines):
        line = lines[i]
        if line.startswith("GIT binary patch") or (
            line.startswith("Binary files ") and line.endswith(" differ")
        ):
            raise DiffError("Binary patches are rejected")
        if line.startswith(("new file mode 120000", "deleted file mode 120000")):
            raise DiffError("Symlink creation/deletion (mode 120000) is rejected")
        if line.startswith("index ") and line.rstrip().endswith("120000"):
            raise DiffError("Symlink mode 120000 is rejected")
        if line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
            raise DiffError("Rename/copy patch headers are rejected for safety")

        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                pending_git_paths = (_strip_ab_prefix(parts[2]), _strip_ab_prefix(parts[3]))
            i += 1
            continue

        if line.startswith("--- "):
            old_raw = line[4:].split("\t")[0].strip()
            if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
                raise DiffError(f"Missing '+++' header after '--- {old_raw}'")
            new_raw = lines[i + 1][4:].split("\t")[0].strip()
            old_path = _strip_ab_prefix(old_raw)
            new_path = _strip_ab_prefix(new_raw)

            if pending_git_paths is not None:
                git_a, git_b = pending_git_paths
                if old_path != "/dev/null" and old_path != git_a:
                    raise DiffError(f"Header mismatch: diff --git {git_a} vs --- {old_path}")
                if new_path != "/dev/null" and new_path != git_b:
                    raise DiffError(f"Header mismatch: diff --git {git_b} vs +++ {new_path}")
                pending_git_paths = None

            if old_path != "/dev/null" and new_path != "/dev/null" and old_path != new_path:
                raise DiffError(f"Cross-file rename in headers rejected: {old_path} -> {new_path}")

            fp = FilePatch(
                old_path=old_path,
                new_path=new_path,
                is_new_file=(old_path == "/dev/null"),
                is_deleted_file=(new_path == "/dev/null"),
            )
            i += 2

            while i < len(lines) and not lines[i].startswith(("diff --git ", "--- ")):
                hline = lines[i]
                if hline.startswith("GIT binary patch") or (
                    hline.startswith("Binary files ") and hline.endswith(" differ")
                ):
                    raise DiffError("Binary patches are rejected")
                m = _HUNK_HEADER_RE.match(hline)
                if not m:
                    if hline == "" and i == len(lines) - 1:
                        i += 1
                        break
                    if hline.startswith("\\ No newline at end of file"):
                        i += 1
                        continue
                    raise DiffError(f"Unexpected line outside hunk: {hline!r}")

                total_hunks += 1
                if total_hunks > max_hunks:
                    raise DiffError(f"Patch exceeds maximum hunks ({max_hunks})")

                old_start = int(m.group(1))
                old_count = int(m.group(2)) if m.group(2) is not None else 1
                new_start = int(m.group(3))
                new_count = int(m.group(4)) if m.group(4) is not None else 1
                hunk_ctx = m.group(5).strip()
                i += 1

                hunk_lines: list[str] = []
                seen_old = 0
                seen_new = 0
                while i < len(lines) and (seen_old < old_count or seen_new < new_count):
                    cur = lines[i]
                    if cur.startswith("\\ No newline at end of file"):
                        i += 1
                        continue
                    if not cur or cur[0] not in (" ", "+", "-"):
                        raise DiffError(f"Malformed hunk line: {cur!r}")
                    prefix = cur[0]
                    if prefix == " ":
                        seen_old += 1
                        seen_new += 1
                    elif prefix == "-":
                        seen_old += 1
                    elif prefix == "+":
                        seen_new += 1
                    hunk_lines.append(cur)
                    i += 1

                if seen_old != old_count or seen_new != new_count:
                    raise DiffError(
                        f"Hunk line count mismatch: expected -{old_count},+{new_count}, "
                        f"got -{seen_old},+{seen_new}"
                    )

                fp.hunks.append(
                    DiffHunk(
                        old_start=old_start,
                        old_count=old_count,
                        new_start=new_start,
                        new_count=new_count,
                        header_context=hunk_ctx,
                        lines=hunk_lines,
                    )
                )

            if not fp.hunks:
                raise DiffError(f"File patch for {fp.new_path} has no hunks")
            patches.append(fp)
            if len(patches) > max_files:
                raise DiffError(f"Patch exceeds maximum files ({max_files})")
        else:
            i += 1

    if not patches:
        raise DiffError("No valid file patches found in diff")
    return patches


def _apply_hunks_to_text(original_text: str, fp: FilePatch) -> tuple[str, int, int]:
    """Apply hunks to original_text in memory with exact context matching and LF/CRLF preservation."""
    has_crlf = "\r\n" in original_text
    has_lf_only = "\n" in original_text.replace("\r\n", "")
    newline = "\r\n" if (has_crlf and not has_lf_only) else "\n"
    if has_crlf and has_lf_only:
        # Preserve dominant line ending; splitlines() normalizes for matching
        newline = "\r\n" if original_text.count("\r\n") >= original_text.count("\n") / 2 else "\n"

    orig_lines = original_text.splitlines()
    had_trailing_nl = original_text.endswith(("\n", "\r"))

    result_lines: list[str] = []
    cursor = 0
    added = 0
    removed = 0
    last_hunk_end = 0

    for hunk in fp.hunks:
        if hunk.old_start == 0 and fp.is_new_file:
            target_idx = 0
        else:
            target_idx = hunk.old_start - 1

        if target_idx < last_hunk_end:
            raise DiffError(f"Overlapping or out-of-order hunks in {fp.new_path}")
        if target_idx < 0 or target_idx > len(orig_lines):
            raise DiffError(
                f"Hunk start {hunk.old_start} out of range (file has {len(orig_lines)} lines)"
            )

        result_lines.extend(orig_lines[cursor:target_idx])
        pos = target_idx
        for hline in hunk.lines:
            op = hline[0]
            content = hline[1:]
            if op == " ":
                if pos >= len(orig_lines) or orig_lines[pos] != content:
                    actual = orig_lines[pos] if pos < len(orig_lines) else "<EOF>"
                    raise DiffError(
                        f"Context mismatch in {fp.new_path} at line {pos + 1}: "
                        f"expected {content!r}, got {actual!r}"
                    )
                result_lines.append(orig_lines[pos])
                pos += 1
            elif op == "-":
                if pos >= len(orig_lines) or orig_lines[pos] != content:
                    actual = orig_lines[pos] if pos < len(orig_lines) else "<EOF>"
                    raise DiffError(
                        f"Deletion mismatch in {fp.new_path} at line {pos + 1}: "
                        f"expected {content!r}, got {actual!r}"
                    )
                pos += 1
                removed += 1
            elif op == "+":
                result_lines.append(content)
                added += 1

        cursor = pos
        last_hunk_end = pos

    result_lines.extend(orig_lines[cursor:])
    if not result_lines:
        return "", added, removed
    joined = newline.join(result_lines)
    if had_trailing_nl or fp.is_new_file:
        joined += newline
    return joined, added, removed


def apply_unified_diff(
    root: Path,
    diff_text: str,
    *,
    dry_run: bool = True,
    max_patch_bytes: int = 200_000,
    max_hunks: int = 50,
    max_files: int = 20,
) -> ApplyResult:
    """Validate and optionally apply a unified diff atomically with hash-verified backup."""
    root_resolved = root.resolve()
    patches = parse_unified_diff(
        diff_text,
        max_patch_bytes=max_patch_bytes,
        max_hunks=max_hunks,
        max_files=max_files,
    )

    staged: list[tuple[str, Path, bool, bytes, bytes | None]] = []
    total_added = 0
    total_removed = 0

    seen_targets: set[str] = set()
    for fp in patches:
        rel = fp.old_path if fp.is_deleted_file else fp.new_path
        if rel in seen_targets:
            raise DiffError(f"Duplicate file patch for {rel}")
        seen_targets.add(rel)

        target_path = validate_rel_path(rel, root_resolved)
        existed = target_path.exists()

        if fp.is_new_file:
            if existed:
                raise DiffError(f"Cannot create file that already exists: {rel}")
            orig_bytes = b""
            orig_text = ""
        else:
            if not existed or not target_path.is_file():
                raise DiffError(f"Target file does not exist: {rel}")
            orig_bytes = target_path.read_bytes()
            if is_binary_bytes(orig_bytes):
                raise DiffError(f"Binary target file rejected: {rel}")
            orig_text = orig_bytes.decode("utf-8")

        new_text, added, removed = _apply_hunks_to_text(orig_text, fp)
        total_added += added
        total_removed += removed
        new_bytes = None if fp.is_deleted_file else new_text.encode("utf-8")
        staged.append((rel, target_path, existed, orig_bytes, new_bytes))

    if dry_run:
        return ApplyResult(
            applied=False,
            files_changed=[item[0] for item in staged],
            snapshot_id=None,
            added_lines=total_added,
            removed_lines=total_removed,
        )

    # Write hash-verified backup snapshot
    snapshot_id = uuid.uuid4().hex[:12]
    backup_root = root_resolved / ".aicli" / "backups"
    snap_dir = backup_root / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    manifest_files: list[dict[str, object]] = []
    for idx, (rel, _target, existed, orig_bytes, _new_bytes) in enumerate(staged):
        sha_before = hashlib.sha256(orig_bytes).hexdigest() if existed else None
        backup_name = f"{idx}.bak"
        if existed:
            (snap_dir / backup_name).write_bytes(orig_bytes)
        manifest_files.append(
            {
                "rel_path": rel,
                "existed": existed,
                "sha256_before": sha_before,
                "backup_file": backup_name if existed else None,
            }
        )

    (snap_dir / "manifest.json").write_text(
        json.dumps({"snapshot_id": snapshot_id, "files": manifest_files}, indent=2),
        encoding="utf-8",
    )

    stack_file = backup_root / "stack.json"
    stack: list[str] = []
    if stack_file.is_file():
        stack = json.loads(stack_file.read_text(encoding="utf-8"))
    stack.append(snapshot_id)
    stack_file.write_text(json.dumps(stack), encoding="utf-8")

    # Apply changes now that all validations and backups succeeded
    for _rel, target_path, _existed, _orig_bytes, new_bytes in staged:
        if new_bytes is None:
            target_path.unlink(missing_ok=True)
        else:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(new_bytes)

    return ApplyResult(
        applied=True,
        files_changed=[item[0] for item in staged],
        snapshot_id=snapshot_id,
        added_lines=total_added,
        removed_lines=total_removed,
    )


def undo_last_patch(root: Path) -> UndoResult:
    """Restore the most recent backup snapshot and verify SHA-256 hashes."""
    root_resolved = root.resolve()
    backup_root = root_resolved / ".aicli" / "backups"
    stack_file = backup_root / "stack.json"
    if not stack_file.is_file():
        return UndoResult(message="Nothing to undo.")

    stack: list[str] = json.loads(stack_file.read_text(encoding="utf-8"))
    if not stack:
        return UndoResult(message="Nothing to undo.")

    snapshot_id = stack.pop()
    snap_dir = backup_root / snapshot_id
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))

    restored: list[str] = []
    removed: list[str] = []
    for entry in manifest["files"]:
        rel = str(entry["rel_path"])
        target = validate_rel_path(rel, root_resolved)
        if entry["existed"]:
            bak_bytes = (snap_dir / str(entry["backup_file"])).read_bytes()
            digest = hashlib.sha256(bak_bytes).hexdigest()
            if digest != entry["sha256_before"]:
                raise DiffError(f"Backup hash mismatch for {rel}: expected {entry['sha256_before']}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bak_bytes)
            restored.append(rel)
        else:
            if target.exists():
                target.unlink()
            removed.append(rel)

    stack_file.write_text(json.dumps(stack), encoding="utf-8")
    return UndoResult(
        restored_files=restored,
        removed_files=removed,
        snapshot_id=snapshot_id,
        message=f"Restored snapshot {snapshot_id}.",
    )


def explain_diff(root: Path, diff_text: str) -> DiffExplanation:
    """Return a structured summary of a unified diff (files, functions, risk flags)."""
    patches = parse_unified_diff(diff_text)
    files: list[str] = []
    functions: list[str] = []
    added = 0
    removed = 0
    hunks_count = 0
    flags: set[str] = set()

    for fp in patches:
        rel = fp.old_path if fp.is_deleted_file else fp.new_path
        files.append(rel)
        if "test" in rel.lower():
            flags.add("touches_tests")
        if rel.endswith((".toml", ".json", ".yaml", ".yml")):
            flags.add("touches_config")
        if fp.is_deleted_file:
            flags.add("deletes_file")

        # Map hunk line ranges to AST functions if Python file exists
        fpath = root / rel
        func_ranges: list[tuple[int, int, str]] = []
        if rel.endswith(".py") and fpath.is_file():
            try:
                tree = ast.parse(fpath.read_text(encoding="utf-8", errors="replace"))
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        func_ranges.append(
                            (getattr(node, "lineno", 1), getattr(node, "end_lineno", 1), node.name)
                        )
            except SyntaxError:
                pass

        for hunk in fp.hunks:
            hunks_count += 1
            h_start = hunk.old_start
            h_end = hunk.old_start + max(hunk.old_count, 1)
            for f_start, f_end, fname in func_ranges:
                if not (h_end < f_start or h_start > f_end):
                    functions.append(f"{rel}:{fname}")
            for hline in hunk.lines:
                if hline.startswith("+"):
                    added += 1
                elif hline.startswith("-"):
                    removed += 1

    if added + removed > 100:
        flags.add("large_patch")
    return DiffExplanation(
        files=files,
        functions_touched=sorted(set(functions)),
        added_lines=added,
        removed_lines=removed,
        hunks=hunks_count,
        risk_flags=sorted(flags),
    )
