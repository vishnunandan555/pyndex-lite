# Benchmark Report 7: `pytest-dev/pytest`

- **Target:** `.bench/pytest` (commit `eb4ba9c`, `78` `.py` files in `src/_pytest/`)
- **Agents:**
  - **Pyndex Agent (`734b3ee8`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`) + `read_file` fallback where needed.
  - **Standard Agent (`1df38a48`):** `standard_bench_agent` using standard codebase exploration tools.
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map repository architecture, core classes/modules, and end-to-end test discovery & execution lifecycle (`config.main` / `pytest_cmdline_main` → `Session` → `perform_collect` → `pytest_runtest_protocol` → `FixtureManager` / `HookCaller`).
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, fixture teardown/resource leaks, or subtle failure modes in `src/_pytest/`.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 43 (`15` shell, `27` `read_file`, `1` `send_message`) | 50 (`47` shell, `2` `read_file`, `1` `send_message`) | +16.3% (`read_file` **-92.6%**) |
| **Tool Output Volume (Chars)** | 128,281 chars (~32,070 tok) | 119,470 chars (~29,867 tok) | **-6.9%** |
| **Tool Output Lines** | 3,094 lines | 2,526 lines | **-18.4%** |
| **LLM New Input Tokens** | 68,407 | 70,304 | +2.8% |
| **LLM Total Input Tokens** (new + cached) | 697,593 | 559,618 | **-19.8%** |
| **LLM Output Tokens** | 15,162 | 12,955 | **-14.6%** |
| **Wall Time** | 105.0s | 89.0s | **-15.2%** |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents mapped `PytestPluginManager`, `Config`, `Node`/`Collector`/`Item`, `Session`/`FSHookProxy`, `SetupState`/`CallInfo`, and `FixtureManager`/`FixtureDef`, tracing the full startup → collection → `runtestprotocol` (`setup`/`call`/`teardown`) → `wrap_session` shutdown lifecycle. The Pyndex agent used **2 `read_file` calls** vs. **27** for the Standard agent, and ran **15.2% faster** (`89.0s` vs `105.0s`) with **19.8% fewer total LLM input tokens**.

### Test 2 — Bugs & Edge Cases Found (Pyndex: 3, Standard: 6)
- **Shared findings (2):**
  1. Fixture finalizers / `pytest_fixture_post_finalizer` leaked when `pytest_fixture_setup` fails before setting `cached_result` or raises a non-`TEST_OUTCOME` `BaseException` (`src/_pytest/fixtures.py:1215-1238, 1297-1313, 1391-1424`).
  2. `SetupState.teardown_exact` aborts remaining node finalizers on non-`TEST_OUTCOME` `BaseException` (`src/_pytest/runner.py:572-605`).
- **Unique to Pyndex Agent (1):**
  - `CaptureManager.item_capture` leaves global capture active if `activate_fixture()` raises outside the `try/finally` block (`src/_pytest/capture.py:864-875`).
- **Unique to Standard Agent (4):**
  - `MonkeyPatch.undo()` aborts remaining restoration if an earlier step raises (`src/_pytest/monkeypatch.py:468-490`).
  - `PYTEST_CURRENT_TEST` leaked on teardown failure / `KeyError` on `pop` (`src/_pytest/runner.py:197-217`).
  - `LoggingPlugin.pytest_runtest_teardown` `KeyError` if `pytest_runtest_setup` aborted early (`src/_pytest/logging.py:868-894`).
  - `wrap_session` skips `pytest_sessionfinish` if `pytest_sessionstart` fails partway through (`src/_pytest/main.py:328-376`).

---

## Relevant Limits Observed on This Repo
- **`@overload` stubs:** `pyndex read main.Session.perform_collect` returned only the 3-line `@overload` stub (`main.py:783-785`), requiring a `read_file` fallback.
- **Large class output truncation:** `pyndex read` on large classes (`Session`, `FixtureManager`, `PytestPluginManager`) exceeded the shell output buffer, requiring targeted `Class.method` reads.
- **Dynamic plugin hooks (`pluggy`):** Because `pytest` dispatches heavily via `config.hook.pytest_*`, static call-graph recall is inherently lower on hook-dispatched paths (47.9% depth-1 recall in `benchmarks/RESULTS.md`).
