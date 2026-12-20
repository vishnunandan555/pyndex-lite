# Benchmark Recap: 7-Repo Agent A/B Study + 60-Symbol Deterministic Suite

This folder (`benchmark/`) and [`benchmarks/RESULTS.md`](../benchmarks/RESULTS.md) evaluate `pyndex.py` (`296 / 300` counted lines, Python stdlib only) from two complementary angles:
1. **Deterministic 60-Symbol Suite (`tests/benchmark_suite.py`):** Compares `pyndex` (`read --neighbors`, `impact --depth 2`, `map --top 30`) against pure-Python regex baselines (**B1**: `±15`-line merged windows; **B2**: full files) across **60** randomly sampled symbols (`random.Random(2026)`) in **6** pinned repositories (`requests`, `click`, `httpx`, `rich`, `pytest`, `flask`), plus `django` (`909` files, `166,718` LOC) for cold/warm indexing scale.
2. **Live Two-Agent A/B Study (`benchmark/01..07`):** Spins up two autonomous coding agents per repository on **7** repositories (`pyndex-lite`, `requests`, `click`, `flask`, `httpx`, `rich`, `pytest`) for two open-ended tasks: **Test 1 (Repo Analysis)** and **Test 2 (Problem / Bug Finding)**. All agent metrics are measured directly from `transcript_full.jsonl`.

---

## Part A — Live Two-Agent A/B Study (7 Repositories)

| Repository | Mode | Tool Calls | `read_file` Calls | Tool Output Chars (~Tok) | Tool Output Lines | LLM Total Input Tok | Wall Time | Bugs Found |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **`pyndex-lite`** (9 files) | Standard | 9 | 3 | 56,863 (~14.2k) | 1,097 | 222,729 | 74.0s | 7 |
| | **Pyndex** | 24 | 4 | **42,915 (~10.7k)** | **848** | 261,117 | 78.0s | **8** |
| **`psf/requests`** (37 files) | Standard | 20 | 16 | 140,671 (~35.2k) | 3,812 | 486,557 | 77.0s | 10 |
| | **Pyndex** | 47 | **2** | 178,270 (~44.6k) | **3,218** | 748,410 | 94.0s | 10 |
| **`pallets/click`** (91 files) | Standard | 40 | 33 | 134,578 (~33.6k) | 3,393 | 962,109 | 121.0s | 6 |
| | **Pyndex** | 53 | **8** | 210,097 (~52.5k) | 3,875 | 1,194,085 | **116.0s** | **8** |
| **`pallets/flask`** (83 files) | Standard | 28 | 19 | 95,433 (~23.9k) | 2,572 | 533,679 | 108.0s | **7** |
| | **Pyndex** | 54 | **2** | 116,567 (~29.1k) | 2,653 | 657,799 | 123.0s | 5 |
| **`encode/httpx`** (23 files) | Standard | 33 | 27 | 170,345 (~42.6k) | 4,929 | 680,606 | 102.0s | 9 |
| | **Pyndex** | 71 | **1** | **169,435 (~42.4k)** | **3,719** | 961,976 | 129.0s | 9 |
| **`Textualize/rich`** (100 files) | Standard | 26 | 19 | 111,571 (~27.9k) | 3,015 | 493,330 | 86.0s | **9** |
| | **Pyndex** | 42 | **2** | 113,327 (~28.3k) | **2,456** | **470,767** | 87.0s | 7 |
| **`pytest-dev/pytest`** (78 files) | Standard | 43 | 27 | 128,281 (~32.1k) | 3,094 | 697,593 | 105.0s | **6** |
| | **Pyndex** | 50 | **2** | **119,470 (~29.9k)** | **2,526** | **559,618** | **89.0s** | 3 |
| **7-Repo Total** | Standard | **199** | **144** | **837,742 (~209.4k)** | **21,912** | **4,076,603** | **673.0s** | **54** |
| | **Pyndex** | **341** | **21** | **950,081 (~237.5k)** | **19,295** | **4,853,772** | **716.0s** | **50** |
| **7-Repo Average** | Standard | **28.4** | **20.57** | **119,677 (~29.9k)** | **3,130** | **582,372** | **96.1s** | **7.7** |
| | **Pyndex** | **48.7** | **3.00** | **135,726 (~33.9k)** | **2,756** | **693,396** | **102.3s** | **7.1** |
| **Overall Delta** | Pyndex vs. Std | +71.4% | **-85.4%** | +13.4% | **-11.9%** | +19.1% | +6.4% | -7.4% |

---

## Part B — Deterministic 60-Symbol Suite (`benchmarks/RESULTS.md`)

Across **60** randomly sampled single-definition symbols (`3–25` call sites) in `requests`, `click`, `httpx`, `rich`, `pytest`, and `flask`:
- **T1 (`read --neighbors`) vs B1 (`±15`-line grep):** median **84.8%** fewer characters (mean `77.3%`, min `1.0%`, max `97.4%`), **0/60 (0.0%) losses**.
- **T1 (`read --neighbors`) vs B2 (full files):** median **98.6%** fewer characters.
- **T2 (`impact --depth 2`) vs B1:** median **99.0%** fewer characters (mean `98.7%`, min `96.6%`, max `99.9%`), **0/60 (0.0%) losses**.
- **T2 (`impact --depth 2`) vs B2:** median **99.9%** fewer characters.
- **T2 Depth-1 Caller Quality (vs AST call-site proxy):** **78.4%** recall, **93.3%** precision (all), **71.7%** precision (`[exact]` only).
- **Scale (`django`, 909 files, 166,718 LOC):** `27.562s` cold index, `25.993s` warm query (`0.121s–1.117s` cold on the 6 main/optional repos).

---

## Overall Comparison & Why Use `pyndex-lite`

1. **85.4% fewer raw file reads (`3.00` vs `20.57` `read_file` calls/repo) and 11.9% fewer inspected lines (`2,756` vs `3,130`):** Agents using `pyndex` navigate by symbol degree (`map`), exact line slices + 1-hop callers/callees (`read --neighbors`), and cycle-safe upstream blast radius (`impact`) instead of blind file-reading loops.
2. **Massive context reduction on targeted symbol & blast-radius tasks:** On the 60-symbol suite, `pyndex` beats `±15`-line regex context by a median of **84.8%** (T1) and **99.0%** (T2) with **0 losses out of 60**, while recovering **78.4%** of depth-1 callers at **93.3%** precision.
3. **Honest trade-offs on open-ended whole-repo audits:** In open-ended bug-hunting across entire large repos, the Pyndex agent made more CLI turns (`48.7` vs `28.4`) and emitted `+13.4%` more raw characters (`135.7k` vs `119.7k`)—mainly because the 300-line Sprint cap required cutting >60-line class outlining and `@overload` stub filtering, and dynamic calls (`.get()`, `.pop()`) fan out as `[candidate]`.
4. **Zero-dependency portability:** Unlike multi-file or third-party AST/LSP servers, `pyndex.py` is **1 file, 296 counted lines, stdlib-only Python 3.10+**, ready to drop into any repo or MCP `2026-07-28` client.
