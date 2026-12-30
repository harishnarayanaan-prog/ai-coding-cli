"""Repository scanner with ignore rules, binary/secret exclusion, and symlink/junction guards."""

from __future__ import annotations

import fnmatch
import hashlib
import os
import stat
from pathlib import Path

from pydantic import BaseModel, Field

from aicli.secrets import is_secret_path

DEFAULT_IGNORE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "__pycache__",
        ".aicli",
        "node_modules",
        "dist",
        "build",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".tox",
        "htmlcov",
    }
)

EXTENSION_LANGUAGES: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".hpp": "C++",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".rs": "Rust",
    ".go": "Go",
    ".md": "Markdown",
    ".json": "JSON",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".txt": "Text",
    ".sh": "Shell",
    ".ps1": "PowerShell",
}


class ScannedFile(BaseModel):
    """Metadata for a single scanned text file."""

    rel_path: str
    size_bytes: int
    sha256: str
    language: str
    line_count: int


class RepoScan(BaseModel):
    """Summary of a scanned repository."""

    root: str
    files: list[ScannedFile] = Field(default_factory=list)
    languages: dict[str, int] = Field(default_factory=dict)
    test_framework: str = "unknown"
    entry_points: list[str] = Field(default_factory=list)
    skipped_binary: int = 0
    skipped_secret: int = 0
    skipped_large: int = 0
    skipped_escape: int = 0


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symlink or Windows junction/reparse point."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(os.path, "isjunction", None)
        if is_junction is not None and is_junction(path):
            return True
        st = path.lstat()
        attrs = getattr(st, "st_file_attributes", 0)
        file_attribute_reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if attrs & file_attribute_reparse_point:
            return True
    except OSError:
        return True
    return False


def is_binary_bytes(data: bytes) -> bool:
    """Heuristic binary file detection using null bytes and control-character ratio."""
    if not data:
        return False
    sample = data[:8192]
    if b"\x00" in sample:
        return True
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError:
        return True
    control = sum(1 for ch in text if ord(ch) < 32 and ch not in ("\n", "\r", "\t"))
    return (control / max(len(text), 1)) > 0.15


def _load_gitignore_patterns(root: Path) -> list[str]:
    gi = root / ".gitignore"
    if not gi.is_file() or is_reparse_or_symlink(gi):
        return []
    patterns: list[str] = []
    try:
        for raw in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            patterns.append(line.rstrip("/"))
    except OSError:
        return []
    return patterns


def _matches_gitignore(rel_posix: str, name: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel_posix, pat):
            return True
    return False


def _detect_test_framework(root: Path, rel_paths: list[str]) -> str:
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file():
        return "pytest"
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            if "pytest" in pyproject.read_text(encoding="utf-8", errors="replace"):
                return "pytest"
        except OSError:
            pass
    for p in rel_paths:
        name = Path(p).name
        if name.startswith("test_") and name.endswith(".py"):
            return "pytest"
    return "unknown"


def _detect_entry_points(root: Path, rel_paths: list[str]) -> list[str]:
    entries: list[str] = []
    for p in rel_paths:
        name = Path(p).name
        if name in {"cli.py", "main.py", "__main__.py"}:
            entries.append(p)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            text = pyproject.read_text(encoding="utf-8", errors="replace")
            if "[project.scripts]" in text:
                entries.append("pyproject.toml:[project.scripts]")
        except OSError:
            pass
    return sorted(set(entries))


def scan_repo(
    root: Path,
    *,
    max_file_bytes: int = 256_000,
    max_files: int = 5000,
) -> RepoScan:
    """Scan a repository safely and return file inventory and summary metadata."""
    root_resolved = root.resolve()
    if not root_resolved.is_dir():
        raise ValueError(f"Repository root is not a directory: {root}")

    gi_patterns = _load_gitignore_patterns(root_resolved)
    scan = RepoScan(root=str(root_resolved))

    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in DEFAULT_IGNORE_DIRS or d.endswith(".egg-info"):
                continue
            cand = current_dir / d
            if is_reparse_or_symlink(cand):
                scan.skipped_escape += 1
                continue
            try:
                if not cand.resolve().is_relative_to(root_resolved):
                    scan.skipped_escape += 1
                    continue
            except OSError:
                scan.skipped_escape += 1
                continue
            rel_dir = cand.relative_to(root_resolved).as_posix()
            if _matches_gitignore(rel_dir, d, gi_patterns):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if len(scan.files) >= max_files:
                break
            fpath = current_dir / fname
            if is_reparse_or_symlink(fpath):
                scan.skipped_escape += 1
                continue
            try:
                resolved_file = fpath.resolve()
                if not resolved_file.is_relative_to(root_resolved):
                    scan.skipped_escape += 1
                    continue
            except OSError:
                scan.skipped_escape += 1
                continue

            rel_posix = fpath.relative_to(root_resolved).as_posix()
            if is_secret_path(rel_posix):
                scan.skipped_secret += 1
                continue
            if _matches_gitignore(rel_posix, fname, gi_patterns):
                continue

            try:
                size = fpath.stat().st_size
            except OSError:
                continue
            if size > max_file_bytes:
                scan.skipped_large += 1
                continue

            try:
                raw = fpath.read_bytes()
            except OSError:
                continue
            if is_binary_bytes(raw):
                scan.skipped_binary += 1
                continue

            digest = hashlib.sha256(raw).hexdigest()
            lang = EXTENSION_LANGUAGES.get(fpath.suffix.lower(), "Other")
            line_count = len(raw.splitlines())
            scan.files.append(
                ScannedFile(
                    rel_path=rel_posix,
                    size_bytes=size,
                    sha256=digest,
                    language=lang,
                    line_count=line_count,
                )
            )
            scan.languages[lang] = scan.languages.get(lang, 0) + 1

    rel_paths = [f.rel_path for f in scan.files]
    scan.test_framework = _detect_test_framework(root_resolved, rel_paths)
    scan.entry_points = _detect_entry_points(root_resolved, rel_paths)
    return scan
