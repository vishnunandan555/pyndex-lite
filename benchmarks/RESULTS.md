# Reproducible Benchmark Results (`tests/benchmark_suite.py`)

Token estimates use `~chars / 4` (approximate). Baselines are pure-Python regex word searches (`\bX\b`) with `±15`-line merged context windows (**B1**) or whole files containing `X` (**B2**).
Reference callers for T2 quality are enclosing functions of `ast.Call` sites found during sampling (a name-based proxy; not a full semantic oracle).

## Overall Summary

- **Symbols tested:** 60 across 6 repositories (10 per repo, `random.Random(2026)`)
- **T1 (`read --neighbors`) vs B1:** median **84.8%** (mean 77.3%, min 1.0%, max 97.4%) | losses vs B1: **0/60 (0.0%)**
- **T1 (`read --neighbors`) vs B2:** median **98.6%** (mean 96.9%, min 71.4%, max 99.8%)
- **T2 (`impact --depth 2`) vs B1:** median **99.0%** (mean 98.7%, min 96.6%, max 99.9%) | losses vs B1: **0/60 (0.0%)**
- **T2 (`impact --depth 2`) vs B2:** median **99.9%** (mean 99.9%, min 99.7%, max 100.0%)
- **T2 Depth-1 Quality (vs name-based AST proxy):** recall **78.4%**, precision (all) **93.3%**, precision (`[exact]` only) **71.7%**

## Index Time Table (Cold vs Warm)

| Repo | Role | Package | Files | LOC | Cold Index (s) | Warm Query (s) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| `requests` (`76dfda3`) | main | `src/requests` | 19 | 6,394 | 0.121s | 0.053s |
| `click` (`656c391`) | main | `src/click` | 17 | 12,491 | 0.193s | 0.090s |
| `httpx` (`e347fb5`) | main | `httpx` | 23 | 8,827 | 0.172s | 0.078s |
| `rich` (`7d14833`) | main | `rich` | 100 | 38,348 | 0.468s | 0.195s |
| `pytest` (`eb4ba9c`) | main | `src/_pytest` | 78 | 40,189 | 1.117s | 0.758s |
| `flask` (`49943b5`) | optional | `src/flask` | 24 | 9,566 | 0.138s | 0.056s |
| `django` (`75c3564`) | stress | `django` | 909 | 166,718 | 27.562s | 25.993s |

## Per-Repository Results (T1, T2, T3 & Quality)

| Repo | T1 vs B1 (med / mean / min / max) | T1 Losses | T2 vs B1 (med / mean / min / max) | T2 Losses | T3 `map` vs Defs | Recall | Prec (All) | Prec (`[exact]`) |
| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| `requests` | 74.2% / 73.2% / 48.0% / 93.6% | 0/10 | 98.5% / 98.2% / 96.9% / 99.9% | 0/10 | 27.4% (4134 vs 5698) | 93.3% | 100.0% | 100.0% |
| `click` | 86.5% / 84.3% / 70.9% / 94.5% | 0/10 | 98.3% / 98.5% / 96.6% / 99.8% | 0/10 | 53.8% (4362 vs 9446) | 88.7% | 100.0% | 60.0% |
| `httpx` | 86.0% / 76.0% / 23.5% / 96.4% | 0/10 | 99.0% / 98.7% / 96.8% / 99.9% | 0/10 | 36.4% (3823 vs 6013) | 82.0% | 90.0% | 90.0% |
| `rich` | 82.7% / 74.9% / 6.9% / 97.4% | 0/10 | 99.5% / 99.0% / 97.3% / 99.8% | 0/10 | 53.8% (4902 vs 10618) | 82.5% | 90.0% | 50.0% |
| `pytest` | 87.5% / 75.8% / 1.0% / 96.9% | 0/10 | 99.4% / 98.9% / 96.7% / 99.9% | 0/10 | 91.6% (3233 vs 38691) | 47.9% | 90.0% | 80.0% |
| `flask` | 81.9% / 79.6% / 55.7% / 94.3% | 0/10 | 99.3% / 99.1% / 97.7% / 99.8% | 0/10 | 34.2% (3310 vs 5031) | 76.1% | 90.0% | 50.0% |

## Worst 3 Symbols per Repo (Lowest T2 Reduction vs B1)

### `requests`
- `has_read` (3 sites): T2 **96.9%** (385 vs 12565 B1 chars), recall 100% (3 found vs 3 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `merge_setting` (8 sites): T2 **97.0%** (308 vs 10214 B1 chars), recall 100% (3 found vs 3 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `merge_cookies` (3 sites): T2 **97.3%** (314 vs 11565 B1 chars), recall 100% (2 found vs 2 ref) — *few baseline grep hits so fixed pyndex header is larger*

### `click`
- `term_len` (13 sites): T2 **96.6%** (1109 vs 32888 B1 chars), recall 100% (6 found vs 6 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `strip_ansi` (5 sites): T2 **98.1%** (2003 vs 106561 B1 chars), recall 100% (5 found vs 5 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `HelpFormatter.section` (3 sites): T2 **98.1%** (371 vs 19868 B1 chars), recall 100% (3 found vs 3 ref) — *few baseline grep hits so fixed pyndex header is larger*

### `httpx`
- `encode_content` (3 sites): T2 **96.8%** (287 vs 8913 B1 chars), recall 100% (2 found vs 2 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `map_httpcore_exceptions` (6 sites): T2 **97.6%** (1007 vs 41399 B1 chars), recall 100% (6 found vs 6 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `quote` (7 sites): T2 **98.2%** (274 vs 15122 B1 chars), recall 100% (2 found vs 2 ref) — *few baseline grep hits so fixed pyndex header is larger*

### `rich`
- `LegacyWindowsTerm.move_cursor_to_column` (3 sites): T2 **97.3%** (184 vs 6906 B1 chars), recall 100% (1 found vs 1 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `Table.add_row.add_cell` (3 sites): T2 **97.5%** (687 vs 27888 B1 chars), recall 100% (1 found vs 1 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `ratio_resolve` (3 sites): T2 **98.3%** (283 vs 16526 B1 chars), recall 100% (1 found vs 1 ref) — *few baseline grep hits so fixed pyndex header is larger*

### `pytest`
- `call_and_report` (3 sites): T2 **96.7%** (174 vs 5256 B1 chars), recall 100% (1 found vs 1 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `get_lock_path` (4 sites): T2 **97.3%** (472 vs 17699 B1 chars), recall 100% (4 found vs 4 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `copymode` (3 sites): T2 **98.4%** (449 vs 28694 B1 chars), recall 50% (1 found vs 2 ref) — *few baseline grep hits so fixed pyndex header is larger*

### `flask`
- `_CollectErrors.raise_any` (3 sites): T2 **97.7%** (703 vs 31155 B1 chars), recall 100% (3 found vs 3 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `Flask.ensure_sync` (14 sites): T2 **98.7%** (906 vs 69070 B1 chars), recall 91% (10 found vs 11 ref) — *few baseline grep hits so fixed pyndex header is larger*
- `get_debug_flag` (4 sites): T2 **99.0%** (426 vs 43300 B1 chars), recall 100% (4 found vs 4 ref) — *few baseline grep hits so fixed pyndex header is larger*

## What This Does Not Measure

- **LLM answer quality & reasoning tokens:** Measures context character/token volume and static caller recall/precision, not end-to-end LLM task accuracy or thinking tokens.
- **Non-call usages:** References in type annotations, decorators, class attributes, strings, or comments are not indexed as call edges.
- **Dynamic dispatch:** Calls via `getattr`, callbacks, plugin hooks, monkey-patching, or `import *` cannot be resolved statically.
