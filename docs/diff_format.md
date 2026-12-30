# Unified Diff Format & Atomicity

`aicli` implements its own unified-diff parser and applier in `src/aicli/diff_engine.py` without shelling out to `patch` or `git apply`.

## Supported Format

- Standard unified diff headers (`--- a/<path>`, `+++ b/<path>`, optional `diff --git a/<path> b/<path>`).
- Hunk headers `@@ -old_start,old_count +new_start,new_count @@`.
- Context (` `), deletion (`-`), and addition (`+`) lines with exact hunk line-count verification.

## Atomicity & Backup

1. Every file and hunk in a multi-file patch is validated in memory before any disk write occurs.
2. Context mismatches, overlapping hunks, or unsafe paths abort the entire patch, leaving the working tree byte-identical.
3. Line endings (`LF` vs `CRLF`) are detected per file and preserved.
4. Before writing, `apply_unified_diff(..., dry_run=False)` stores original file bytes and SHA-256 digests under `.aicli/backups/<snapshot_id>/`.
5. `undo_last_patch` verifies backup SHA-256 hashes before restoring and removes newly created files; repeated `undo` calls are safe no-ops.
