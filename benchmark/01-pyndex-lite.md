# Benchmark Report 1: `pyndex-lite` (Self-Benchmark, Tiny Repo)

- **Target:** `/tmp/bench_repos/pyndex-lite` (commit `353006c`, `9` `.py` files)
- **Agents:**
  - **Pyndex Agent (`fbca0a87`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`) + fallback `read_file`/`run_command` when needed.
  - **Standard Agent (`ab05ee65`):** `standard_bench_agent` using standard codebase exploration tools (no mention of `pyndex` or `grep` in prompt).
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map architecture, core symbols, and end-to-end execution flow.
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, resource leaks, or silent failure modes with exact paths, symbols, and line numbers.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 9 (`5` shell, `3` `read_file`, `1` `send_message`) | 24 (`19` shell, `4` `read_file`, `1` `send_message`) | +166.7% (more granular calls) |
| **Tool Output Volume (Chars)** | 56,863 chars (~14,215 tok) | 42,915 chars (~10,728 tok) | **-24.5%** |
| **Tool Output Lines** | 1,097 lines | 848 lines | **-22.7%** |
| **LLM New Input Tokens** | 87,226 | 48,835 | **-44.0%** |
| **LLM Total Input Tokens** (new + cached) | 222,729 | 261,117 | +17.2% |
| **LLM Output Tokens** | 12,844 | 14,012 | +9.1% |
| **Wall Time** | 74.0s | 78.0s | +5.4% |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents accurately mapped `main` → `run_mcp` / `run_query` → `sync_repo` → `extract_file` / `extract_imports` / `call_name` → `resolve_edges` → `query_map` / `query_read` / `query_impact`, including the 3-table SQLite schema and `exact`/`candidate`/`external` confidence rules.

### Test 2 — Bugs & Edge Cases Found
Both agents independently uncovered the same core issues:
1. Unclosed SQLite connection leak on corrupt `.pyndex.db` fallback (`sync_repo`, `pyndex.py:134-140`, triggering `ResourceWarning`).
2. Unescaped SQL `LIKE` wildcards (`_`, `%`) in `resolve_symbol` (`pyndex.py:174-175`).
3. Chained/subscript/2-arg `super()` calls collapsing to bare names in `call_name` (`pyndex.py:19-26`), risking false `exact` same-module matches.
4. AST extraction blind spots in `extract_file.visit` (`pyndex.py:52-67`): defs inside `if`/`try`/`with` skipped, decorator/default-arg/class-body calls omitted, nested closures inside methods missing `self.` resolution.
5. Candidate edge deduplication dropping distinct same-line calls (`resolve_edges`, `pyndex.py:76-77`).
6. Unordered `LIMIT 1` in multi-level inherited `Class.method` lookup (`resolve_symbol`, `pyndex.py:181-185`).
7. Unaggregated `via_line` and `depth <= 0` handling in `query_impact` (`pyndex.py:226-233`).
8. *(Pyndex agent only)* Falsy non-dict `params`/`arguments` coercion (`[]`, `0`, `""`) in `run_mcp` (`pyndex.py:301, 313`).

---

## Relevant Limits Observed on This Repo
- **Small-repo granularity trade-off:** Because `pyndex-lite` has only 9 `.py` files and `pyndex.py` is 357 lines, reading `pyndex.py` in a few `read_file` chunks used fewer tool calls (`9` vs `24`) and less total cached input (`222.7k` vs `261.1k`) than issuing 19 separate `pyndex` CLI queries.
- **Module-level code:** `pyndex` does not index module-level constants (`SKIP_DIRS`, `SCHEMA`, `MCP_TOOLS`) or `__main__` guards, so the Pyndex agent fell back to `read_file` 4 times.
