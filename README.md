# pyndex-lite

> **Event:** Code Olympics Winter Championship 2026  
> **Discipline:** **Sprint** (max 300 counted lines, Python 3 standard library only)  
> **Build Window:** Friday 18 Dec 2026, 18:00 UTC → Monday 21 Dec 2026, 18:00 UTC

A zero-dependency, single-file Python code graph & MCP (`2026-07-28`) stdio server built specifically for **AI coding agents**, powered by Python's built-in `ast` and `sqlite3`.

Instead of forcing agents into blind `grep` searches and 500-line file reads, `pyndex.py` builds an incrementally synced symbol and call graph with **honest static resolution**—explicitly tagging every edge as `exact`, `candidate`, or `external`.

---

## Hackathon Rules & Sprint Constraints

1. **300-Line Hard Ceiling:** `python3 sprint_count.py` must report **≤ 300 counted lines** across all non-test source files (`299 / 300` currently).
2. **120-Character Line Limit:** Lines over 120 characters count as `ceil(len / 120)` lines (currently `0` penalty lines).
3. **Standard Library Only:** Zero third-party packages, zero vendored code, and zero external config/rule files performing program logic (Python 3.10+).
4. **Free Assets (0 Sprint lines):** Tests (`tests/`, `test_*.py`), `README.md`, `.gitignore`, comments, and Python docstrings. `sprint_count.py` excludes itself.
5. **Explainability & AI Disclosure:** Every line is explainable by the author, with AI tool usage disclosed below.

---

## Quickstart & CLI Usage

No installation required—just Python 3.10+ and `pyndex.py`:

```bash
# 1. Architectural skeleton ranked by graph degree
python3 pyndex.py map . --top 10

# 2. Read exact symbol source lines (+ 1-hop callers/callees; outlines large classes)
python3 pyndex.py read query_impact --dir . --neighbors

# 3. Cycle-safe multi-hop upstream blast radius
python3 pyndex.py impact sync_repo --dir . --depth 3

# 4. Start the stateless MCP 2026-07-28 stdio server
python3 pyndex.py mcp .
```

All query commands (`map`, `read`, `impact`) run lazy auto-sync automatically before querying and support `--json` for machine-readable output.

---

## Design Decisions

* **Agent-Focused Surface (`map`, `read`, `impact`, `mcp`):** Prioritizes the high-ROI primitives agents need while keeping the entire core cleanly under 300 Sprint lines.
* **SQLite 3-Table Graph (`.pyndex.db` with temp fallback):** `files`, `symbols`, and `edges` with `ON DELETE CASCADE`; automatically falls back to `/tmp/pyndex_<hash>.db` when targeting read-only directories.
* **Lazy `(mtime_ns, size)` Auto-Sync:** Every CLI/MCP query checks disk timestamps first, skips `@typing.overload` stubs so they never shadow real implementations, records `SyntaxError`/`UnicodeDecodeError` per file without crashing, and re-resolves cross-file edges whenever files change.
* **Honest Edge Confidence:**
  * `exact` — `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports & aliases, or same-file definitions.
  * `candidate` — dynamic attribute calls (`obj.method()`) fanned out across non-self repo matches (capped at 8) and explicitly flagged `[candidate]`.
  * `external` — stdlib, builtins, or third-party calls (`dst_id = NULL`).
* **Large-Class Outline Protection:** `read` on classes spanning >60 lines returns the class header plus a child-method line index instead of dumping hundreds of lines into agent context.
* **Cycle-Safe Recursive CTE:** `impact` tracks a comma-delimited visited-ID string (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion terminate cleanly, propagating `candidate` confidence if any hop is `candidate`.
* **Stateless MCP `2026-07-28` Stdio Server:** Newline-delimited JSON-RPC 2.0 (`server/discover`, `tools/list`, `tools/call` for `repo_map`, `repo_read`, `repo_impact`) with `-32700`, `-32601`, and `-32602` error handling.

---

## Measured Production Benchmarks (Agent A/B Comparison)

Tested with two independent coding agents solving identical architecture, 2-hop blast-radius, and lifecycle analysis tasks—one restricted to standard `rg` + `read_file`, the other using `pyndex.py` only:

| Repository | Metric | Baseline (`rg` + `read_file`) | `pyndex.py` Only | Delta |
| :--- | :--- | :---: | :---: | :---: |
| **`psf/requests`** (`src/requests`) | Tool calls | `32` | **`10`** | **-69% calls** |
| | Lines inspected | `~3,018` | **`~751`** | **-75% lines** |
| | Context inspected | `~110,500` chars | **`~31,320` chars** | **-72% context** |
| **`pallets/click`** (`17` files, `12,491` LOC) | Tool calls | `29` | **`12`** | **-59% calls** |
| | Lines inspected | `~2,240` | **`~605`** | **-73% lines** |
| | Context inspected | `~91,400` chars | **`~27,430` chars** | **-70% context** |

---

## Verification

```bash
# Check Sprint line budget (must be <= 300)
python3 sprint_count.py

# Run full unit & integration test suite (16 tests, includes live MCP subprocess tests)
python3 -m unittest discover -s tests -v
```

---

## Known Limitations

* **Static Python AST only:** Dynamic dispatch (`getattr`, monkey-patching, closures returned at runtime, `import *`) cannot be resolved statically and is tagged `candidate` or `external`.
* **Candidate name collisions:** Common dynamic method names (e.g., `.get()`, `.invoke()`) can create `[candidate]` links across unrelated classes; use `--exact-only` on `impact` to filter to statically certain call paths.

---

## AI Tool Usage Disclosure

*Built with AI coding assistance for planning, implementation, iterative real-repo benchmarking, refactoring under the 300-line Sprint cap, and test generation; all architecture decisions, edge-confidence semantics, and final code were reviewed and verified by the author.*
