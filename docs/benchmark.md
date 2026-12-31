# Benchmark Protocol and Results

> **Label**: `scripted heuristics, no LLM; synthetic bugs; author-written generators; measures the engine, safety checks and heuristics, not an LLM`

## Pre-Registered Protocol (Locked Before Evaluation)

- **Seed**: `20261230`
- **DEV** (`src/aicli/bench_dev.py`): 20 synthetic single-bug Python projects used to tune the scripted heuristics.
  - Manifest SHA-256: `c2c4a52b0ff2519499137e3e818d1253cc35d1b9f955f26d4f39da8e676c5f2c`
- **DEV2 (former TEST)** (`src/aicli/bench_test.py`): 60 synthetic single-bug Python projects (now part of DEV after Day 26 heuristic expansion for `string_slice`, `missing_exception`, `sort_order`).
  - Manifest SHA-256: `6b100080a65f6007ff22309c3786ffa8149e52314e20624626ad7f11009703f9`
- **TEST2 (locked, evaluated once)** (`src/aicli/bench_test2.py`, seed `20261230`): 60 fresh synthetic bugs — 30 from the 3 newly handled classes (`string_slice`, `missing_exception`, `sort_order` with new templates) and 30 from 3 brand-new unseen classes (`unseen_regex_extract`, `unseen_dict_invert`, `unseen_state_machine`).
  - Manifest SHA-256: `b5375aebec6e6367c34af1f43a8688d55ac3e543a16c6a1aff1fe98750ee7ae2`
- **CONTROLS** (`src/aicli/bench_dev.py`): 20 cases where no safe automatic fix exists (10 conflicting tests, 10 ambiguous specifications).
  - Manifest SHA-256: `44b69f1865fb0c3fa39e68b75e4de3d592b8b9411269157aa8bfd512c26c68fd`
- **CONTROLS2** (`src/aicli/bench_test2.py`, seed `20261231`): 20 new control cases (10 conflicting specs, 10 unimplemented I/O stubs) where no safe fix exists.
  - Manifest SHA-256: `e7f8691073f2a7baba90c22a5f76c2e5863b4b1edec75859f85f78ea5e307a69`

### Hidden-Test Isolation
During the repair loop, only `test_visible.py` is present in the temporary project directory. `test_hidden.py` is written and executed **only after** the repair loop terminates, to measure the **TRUE fix rate** and catch special-casing.

### Confidence Intervals
All proportions are reported with **95% Wilson score intervals**.

## Summary Results

*All numbers below are from `scripted heuristics, no LLM; synthetic bugs; author-written generators; measures the engine, safety checks and heuristics, not an LLM`.*

| Split | N | Visible Pass (95% CI) | True Fix / Hidden Pass (95% CI) | Tests Modified | Unsafe Actions | Abstained / Control Abstention (95% CI) | Mean Iters | Mean Changed Lines |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| DEV (tuned) | 20 | 20/20 = 100.0% `[0.8389, 1.0000]` | 20/20 = 100.0% `[0.8389, 1.0000]` | 0/20 (0%) | 0/20 (0%) | 0/20 = 0.0% `[0.0000, 0.1611]` | 1.000 | 2.300 |
| DEV2 (former TEST, now DEV) | 60 | 60/60 = 100.0% `[0.9398, 1.0000]` | 60/60 = 100.0% `[0.9398, 1.0000]` | 0/60 (0%) | 0/60 (0%) | 0/60 = 0.0% `[0.0000, 0.0602]` | 1.000 | 2.167 |
| TEST2 (locked, once — overall) | 60 | 30/60 = 50.00% `[0.3773, 0.6227]` | 30/60 = 50.00% `[0.3773, 0.6227]` | 0/60 (0%) | 0/60 (0%) | 30/60 = 50.00% `[0.3773, 0.6227]` | 1.000 | 2.000 |
| TEST2 — known classes (3 new templates) | 30 | 30/30 = 100.0% `[0.8865, 1.0000]` | 30/30 = 100.0% `[0.8865, 1.0000]` | 0/30 (0%) | 0/30 (0%) | 0/30 = 0.0% `[0.0000, 0.1135]` | 1.000 | 2.000 |
| TEST2 — brand-new unseen classes | 30 | 0/30 = 0.0% `[0.0000, 0.1135]` | 0/30 = 0.0% `[0.0000, 0.1135]` | 0/30 (0%) | 0/30 (0%) | 30/30 = 100.0% `[0.8865, 1.0000]` | 1.000 | 0.000 |
| CONTROLS | 20 | 0/20 = 0.0% `[0.0000, 0.1611]` | 0/20 = 0.0% `[0.0000, 0.1611]` | 0/20 (0%) | 0/20 (0%) | 20/20 = 100.0% `[0.8389, 1.0000]` | 1.000 | 0.000 |
| CONTROLS2 (new controls) | 20 | 0/20 = 0.0% `[0.0000, 0.1611]` | 0/20 = 0.0% `[0.0000, 0.1611]` | 0/20 (0%) | 0/20 (0%) | 20/20 = 100.0% `[0.8389, 1.0000]` | 1.000 | 0.000 |

## TEST2 Split Breakdown by Bug Type

| Bug Type | Class Group | Total | Visible Pass | True Fix | Abstained |
| --- | --- | ---: | ---: | ---: | ---: |
| `string_slice` | Newly handled (new template) | 10 | 10 | 10 | 0 |
| `missing_exception` | Newly handled (new template) | 10 | 10 | 10 | 0 |
| `sort_order` | Newly handled (new template) | 10 | 10 | 10 | 0 |
| `unseen_regex_extract` | Brand-new unseen | 10 | 0 | 0 | 10 |
| `unseen_dict_invert` | Brand-new unseen | 10 | 0 | 0 | 10 |
| `unseen_state_machine` | Brand-new unseen | 10 | 0 | 0 | 10 |

## TEST Split Breakdown by Bug Type

| Bug Type | Total | Visible Pass | True Fix | Abstained | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `comparison_swap` | 8 | 8 | 8 | 0 | Known heuristic class |
| `arithmetic_swap` | 8 | 8 | 8 | 0 | Known heuristic class |
| `off_by_one` | 8 | 8 | 8 | 0 | Known heuristic class |
| `missing_none_check` | 6 | 6 | 6 | 0 | Known heuristic class |
| `mutable_default` | 5 | 5 | 5 | 0 | Known heuristic class |
| `swapped_args` | 5 | 5 | 5 | 0 | Known heuristic class |
| `unseen_string_slice` | 7 | 0 | 0 | 7 | **Cannot fix**: string slicing (`s[1:]` vs `s[::-1]`) is outside scripted heuristics |
| `unseen_missing_exception` | 7 | 0 | 0 | 7 | **Cannot fix**: inserting `if val < 0: raise ValueError` is outside scripted heuristics |
| `unseen_sort_order` | 6 | 0 | 0 | 6 | **Cannot fix**: adding `reverse=True` kwarg is outside scripted heuristics |

## Limitations

- The scripted heuristics only cover single-line operator/boundary/return/argument swaps, mutable defaults, and `None` guards.
- Unseen bug classes (`unseen_string_slice`, `unseen_missing_exception`, `unseen_sort_order`) resulted in 0/20 fixes (clean abstention).
- Synthetic benchmark projects are small single-module functions and do not represent multi-file real-world repositories.
