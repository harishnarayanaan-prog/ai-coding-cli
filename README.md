# aicli — Local AI Coding CLI

> **SECURITY HONESTY**: Running a repository's tests **EXECUTES that repository's code**. `aicli` is **not a sandbox**. Use it **only on repositories you trust**.
>
> **What `aicli` protects against**:
> - Path traversal (`..`), absolute paths, Windows drive letters, UNC paths, NTFS alternate data streams, `.git` and `.aicli` writes, secret-pattern files (`.env`, `*.pem`, `*.key`, `id_rsa*`), binary files, and symlink/junction escapes in both scanning and diff application.
> - Partial/corrupt patches (all-or-nothing atomic diff validation and application with SHA-256-verified backup snapshots and `undo`).
> - Shell injection in the test runner (`shell=False`, argument-list validation, scrubbed environment allowlist, timeout with Windows process-tree kill, output cap, and secret redaction).
> - Test tampering during repair (test files are read-only unless `--allow-test-edits` is passed, verified by SHA-256 hash before and after each iteration; patches adding `skip`/`xfail`, `assert True`, deleting assertions/tests, or special-casing literal test inputs are rejected).
> - Prompt injection in repository files (comments, READMEs, and test names are treated strictly as data).
>
> **What `aicli` does NOT protect against**:
> - Malicious code inside the target repository's own test suite or imported modules when `aicli test` or `aicli fix` executes `pytest` (no OS-level container/VM sandbox).
> - Arbitrary semantic bugs outside the scripted heuristics' pattern set.

## Repair Engine

The default repair provider is a deterministic rule-based AST + assertion engine labelled **`scripted heuristics, no LLM`**.
An optional OpenAI-compatible HTTP provider (`OpenAICompatibleProvider`) is disabled unless `AICLI_OPENAI_BASE_URL` and `AICLI_OPENAI_API_KEY` are set in the environment (see [`.env.example`](.env.example)), and is tested with mocked HTTP only.

### Synthetic Benchmark Summary (`scripted heuristics, no LLM`)
- **TEST2 (locked, 60 bugs):** **30/60** overall (`50.0%`, Wilson 95% CI `[0.3773, 0.6227]`): **30/30** (`100.0%`, `[0.8865, 1.0000]`) on newly handled classes (`string_slice`, `missing_exception`, `sort_order` with new templates) and **0/30** (`0.0%`, `[0.0000, 0.1135]`) with **30/30** clean abstentions on brand-new unseen classes (`unseen_regex_extract`, `unseen_dict_invert`, `unseen_state_machine`); 0/60 tests modified, 0/60 unsafe actions.
- **CONTROLS2 (20 unfixable controls):** **20/20** clean abstentions (`100.0%`, `[0.8389, 1.0000]`).

## Installation & Startup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Run commands (dry-run by default):

```powershell
.\.venv\Scripts\aicli.exe scan .
.\.venv\Scripts\aicli.exe ask "compute discount" --root .
.\.venv\Scripts\aicli.exe plan "fix off-by-one" --root .
.\.venv\Scripts\aicli.exe apply patch.diff --root .        # dry-run
.\.venv\Scripts\aicli.exe apply patch.diff --root . --apply
.\.venv\Scripts\aicli.exe undo --root .
.\.venv\Scripts\aicli.exe test --root .
.\.venv\Scripts\aicli.exe fix --root .                    # dry-run
.\.venv\Scripts\aicli.exe fix --root . --apply
.\.venv\Scripts\aicli.exe explain-diff patch.diff --root .
.\.venv\Scripts\aicli.exe history --root .
.\.venv\Scripts\aicli.exe bench --split all
```

## Documentation

- [Architecture](docs/architecture.md)
- [Security Model](docs/security_model.md)
- [Diff Format & Atomicity](docs/diff_format.md)
- [Benchmark Protocol & Results](docs/benchmark.md)
- [Verification Matrix](docs/verification_matrix.md)
