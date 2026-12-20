# Benchmark Report 4: `pallets/flask`

- **Target:** `/tmp/bench_repos/flask` (commit `49943b5`, `83` `.py` files)
- **Agents:**
  - **Pyndex Agent (`8213f961`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`) + `read_file` fallback where needed.
  - **Standard Agent (`96e7a7df`):** `standard_bench_agent` using standard codebase exploration tools.
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map repository architecture, core classes/functions, and end-to-end WSGI/CLI request dispatch lifecycle (`Flask.__call__` → `wsgi_app` → `request_context` → `full_dispatch_request` → `dispatch_request`).
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, context/teardown pitfalls, or subtle failure modes in `src/flask/`.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 28 (`8` shell, `19` `read_file`, `1` `send_message`) | 54 (`51` shell, `2` `read_file`, `1` `send_message`) | +92.9% (`read_file` **-89.5%**) |
| **Tool Output Volume (Chars)** | 95,433 chars (~23,858 tok) | 116,567 chars (~29,141 tok) | +22.1% |
| **Tool Output Lines** | 2,572 lines | 2,653 lines | +3.1% |
| **LLM New Input Tokens** | 67,624 | 92,980 | +37.5% |
| **LLM Total Input Tokens** (new + cached) | 533,679 | 657,799 | +23.3% |
| **LLM Output Tokens** | 13,637 | 16,393 | +20.2% |
| **Wall Time** | 108.0s | 123.0s | +13.9% |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents accurately mapped Flask 3.2's sans-IO split (`src/flask/sansio/scaffold.py`, `app.py`, `blueprints.py`), unified `AppContext` (`src/flask/ctx.py`, replacing `RequestContext`), `ContextVar`-backed `LocalProxy` globals, and the full WSGI + Click CLI dispatch paths. The Pyndex agent needed only **2 `read_file` calls** (vs. **19** for the Standard agent).

### Test 2 — Bugs & Edge Cases Found (Pyndex: 5, Standard: 7)
- **Shared findings (2):**
  1. `stream_with_context` omits `ctx.has_request` check and breaks `ContextVar.reset` across threads/contexts (`src/flask/helpers.py:124-149`).
  2. `_CollectErrors` suppresses `BaseException`s and produces nested `ExceptionGroup`s across `do_teardown_request`, `do_teardown_appcontext`, and `AppContext.pop` (`src/flask/helpers.py:654-679`, `src/flask/ctx.py:482-504`).
- **Unique to Pyndex Agent (3):**
  - `copy_current_request_context` fails to check `original.has_request` (`src/flask/ctx.py:193-199`).
  - `Flask.__init_subclass__` globally mutates `Flask` and double-wraps multi-level subclasses (`src/flask/app.py:251-306`).
  - `FlaskClient.session_transaction` pushes/pops `ctx` twice, running `self._request.close()` and teardowns prematurely (`src/flask/testing.py:164-177`).
- **Unique to Standard Agent (5):**
  - `AppContext.push()` leaks `_cv_app` on partial failure (`src/flask/ctx.py:420-444`).
  - `wsgi_app` misses exceptions raised by `response(environ, start_response)` when calling `ctx.pop(error)` (`src/flask/app.py:1656-1677`).
  - `FlaskClient.open` leaks `_new_contexts` on exception and misses `builder.close()` (`src/flask/testing.py:210-250`).
  - `Flask.make_response(None)` raises `RuntimeError` instead of `TypeError` outside a request context (`src/flask/app.py:1349-1355`).
  - `FlaskGroup.get_command` pushes `app.app_context()` eagerly during command lookup (`src/flask/cli.py:631-634`).

---

## Relevant Limits Observed on This Repo
- **`@t.overload` stubs:** `pyndex read helpers.stream_with_context` returned only the 3-line `@t.overload` stub (`src/flask/helpers.py:52-54`), requiring a `read_file` fallback.
- **`[candidate]` over-matching on common names:** `impact AppContext.pop` and `read --neighbors` included unrelated `dict.pop` / `dict.get` calls across `cli.py` and `sansio/app.py` as `[candidate]` edges.
