"""Secret file detection and secret value redaction utilities."""

from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

SECRET_FILE_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "id_rsa",
    "id_rsa.*",
    "id_dsa",
    "id_ed25519",
    "id_ed25519.*",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "secrets.toml",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".htpasswd",
)

SAFE_ENV_EXAMPLES: frozenset[str] = frozenset({".env.example", ".env.template", ".env.sample"})

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{16,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{12,}"),
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key|password|passwd|private[_-]?key)\b\s*([:=])\s*['\"]?([A-Za-z0-9/+=._\-]{8,})['\"]?"
    ),
)


def is_secret_path(rel_path: str) -> bool:
    """Return True if a relative path matches known secret-file patterns."""
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    name = PurePosixPath(norm).name.lower()
    if name in SAFE_ENV_EXAMPLES:
        return False
    for pattern in SECRET_FILE_PATTERNS:
        if fnmatch.fnmatch(name, pattern):
            return True
    parts = [p.lower() for p in PurePosixPath(norm).parts]
    if ".aws" in parts or ".ssh" in parts:
        return True
    return False


def redact_secrets(text: str) -> str:
    """Redact secret-like tokens and key/value assignments from text."""
    if not text:
        return text
    result = text
    for pat in _SECRET_VALUE_PATTERNS[:4]:
        result = pat.sub("[REDACTED]", result)
    result = _SECRET_VALUE_PATTERNS[4].sub(r"\1[REDACTED]", result)
    result = _SECRET_VALUE_PATTERNS[5].sub(r"\1\2[REDACTED]", result)
    return result
