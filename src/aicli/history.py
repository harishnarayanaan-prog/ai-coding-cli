"""Session history logging in JSONL with automatic secret redaction."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from aicli.secrets import redact_secrets


class HistoryEntry(BaseModel):
    """A single session log event."""

    timestamp: str
    command: str
    summary: str
    exit_code: int = 0


def append_history(root: Path, command: str, summary: str, *, exit_code: int = 0) -> None:
    """Append a secret-redacted event to .aicli/history.jsonl."""
    aicli_dir = root.resolve() / ".aicli"
    aicli_dir.mkdir(parents=True, exist_ok=True)
    log_path = aicli_dir / "history.jsonl"
    entry = HistoryEntry(
        timestamp=datetime.now(UTC).isoformat(),
        command=redact_secrets(command),
        summary=redact_secrets(summary),
        exit_code=exit_code,
    )
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(entry.model_dump_json() + "\n")


def read_history(root: Path, *, limit: int = 50) -> list[HistoryEntry]:
    """Read recent session history entries from .aicli/history.jsonl."""
    log_path = root.resolve() / ".aicli" / "history.jsonl"
    if not log_path.is_file():
        return []
    entries: list[HistoryEntry] = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            entries.append(HistoryEntry.model_validate_json(line))
        except Exception:
            continue
    return entries[-limit:]
