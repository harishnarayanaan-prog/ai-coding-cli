# Architecture

`aicli` is organized into single-responsibility modules under `src/aicli/`:

- `secrets.py`: Secret-file pattern matching and regex-based secret redaction.
- `repo.py`: Repository scanner with ignore rules, size/binary/secret limits, and symlink/junction escape guards.
- `retrieval.py`: AST function/class chunking and deterministic BM25 retrieval (`ask`, `plan`) with `path:start-end` citations.
- `diff_engine.py`: Unified diff generator, strict parser/validator, atomic applier, SHA-256-verified backup/undo, and `explain_diff`.
- `runner.py`: Controlled `shell=False` subprocess test runner with allowlisted environment, timeout, Windows `taskkill /F /T` tree kill, output cap, and pytest failure parser.
- `safety.py`: Repair-loop anti-cheating and test-file hash verification.
- `provider.py`: `ScriptedHeuristicsProvider` ("scripted heuristics, no LLM") and optional `OpenAICompatibleProvider` (env-gated).
- `repair.py`: Bounded repair loop with dry-run default and no-progress stopping.
- `history.py`: Secret-redacted JSONL session log (`.aicli/history.jsonl`).
- `cli.py`: Typer CLI entrypoint.
- `bench_dev.py`, `bench_test.py`, `benchmark.py`: Separate DEV/TEST/CONTROLS synthetic benchmark generators and Wilson-interval evaluator.

```mermaid
flowchart LR
    CLI["cli.py (Typer)"] --> Repo["repo.py (Scanner)"]
    CLI --> Ret["retrieval.py (BM25 + AST)"]
    CLI --> Diff["diff_engine.py (Parser + Atomic Apply + Undo)"]
    CLI --> Repair["repair.py (Repair Loop)"]
    Repair --> Runner["runner.py (shell=False + Scrubbed Env)"]
    Repair --> Prov["provider.py (Scripted Heuristics / Optional HTTP)"]
    Repair --> Safety["safety.py (Test Hash + Anti-Cheat)"]
    Repair --> Diff
    CLI --> Hist["history.py (Redacted JSONL)"]
    CLI --> Bench["benchmark.py (DEV / TEST / CONTROLS)"]
```
