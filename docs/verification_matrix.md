# Verification Matrix

| Feature / Requirement | Module | Verification | Status |
| --- | --- | --- | --- |
| Repo scanner (ignores, size, binary, secret, symlink/junction) | `src/aicli/repo.py` | `tests/test_repo_retrieval.py` | Unit-test verified |
| BM25 + AST retrieval (`ask`, `plan`, citations) | `src/aicli/retrieval.py` | `tests/test_repo_retrieval.py`, `tests/test_cli_and_properties.py` | Unit-test verified |
| Unified diff parser, atomic apply, CRLF, backup/undo, `explain-diff` | `src/aicli/diff_engine.py` | `tests/test_diff_engine.py`, Hypothesis roundtrip | Unit-test verified |
| Controlled test runner (`shell=False`, scrubbed env, timeout tree kill, output cap) | `src/aicli/runner.py` | `tests/test_runner.py` | Integration-test verified |
| Repair anti-cheating & test-hash verification | `src/aicli/safety.py` | `tests/test_repair_and_safety.py` | Unit-test verified |
| Scripted heuristics repair (`scripted heuristics, no LLM`) | `src/aicli/provider.py`, `src/aicli/repair.py` | `tests/test_repair_and_safety.py`, DEV/TEST/CONTROLS benchmark | Unit-test verified |
| Optional OpenAI-compatible HTTP provider | `src/aicli/provider.py` | `test_openai_compatible_provider_mocked_http` | Mock-verified |
| Redacted JSONL session log (`history`) | `src/aicli/history.py` | `tests/test_repair_and_safety.py`, `tests/test_cli_and_properties.py` | Unit-test verified |
| Typer CLI (`scan`, `ask`, `plan`, `diff`, `apply`, `undo`, `test`, `fix`, `bench`, `history`, `explain-diff`) | `src/aicli/cli.py` | `tests/test_cli_and_properties.py` | Integration-test verified |
| Code style & static lint | `pyproject.toml` | `ruff check src tests` | Lint verified |
