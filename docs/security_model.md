# Security Model

## Trust Boundary

1. **Repository code execution**: `aicli test` and `aicli fix` execute the target repository's test suite (`pytest`). Because Python tests can import and execute arbitrary code, `aicli` is **not a sandbox** and must only be run on trusted repositories.
2. **Repository text as data**: Comments, READMEs, docstrings, and test names are never interpreted as shell commands or agent instructions.

## Controls Implemented

- **Path & Patch Validation** (`diff_engine.py`):
  - Rejects `..` traversal, POSIX/Windows absolute paths, drive letters (`C:\`, `D:foo`), UNC paths (`\\server\share`), NTFS alternate data streams (`:`), `.git/*`, `.aicli/*`, secret-pattern files, binary files, symlink mode `120000`, and `rename`/`copy` headers.
  - Checks every existing path component for symlinks or Windows junctions/reparse points.
- **Subprocess Runner** (`runner.py`):
  - `shell=False` with strict `argv` validation rejecting shell executables (`cmd`, `powershell`, `bash`, `sh`) and metacharacters (`;&|`$><\n\r`).
  - Environment scrubbed to an explicit allowlist (`ENV_ALLOWLIST`).
  - Enforced timeout with Windows process-tree termination (`taskkill /F /T /PID`).
  - Output size cap and secret redaction.
- **Repair Anti-Cheating** (`safety.py`):
  - Test files are protected by default (`--allow-test-edits` off) and verified by SHA-256 before and after each iteration.
  - Rejects patches that add `skip`/`xfail` markers, `assert True`, delete test functions/assertions, or special-case literal test inputs.
- **Secret Hygiene** (`secrets.py`, `history.py`):
  - Secret-like tokens (`sk-*`, `ghp_*`, `AKIA*`, `Bearer *`, `api_key=...`) are redacted in runner output and `.aicli/history.jsonl`.
