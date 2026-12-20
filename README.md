# pyndex-lite

<p align="left">
  <img src="https://img.shields.io/badge/Sprint-296%20%2F%20300%20lines-brightgreen?style=flat-square" alt="Sprint 296/300 lines" />
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+ stdlib only" />
  <img src="https://img.shields.io/badge/MCP-2026--07--28%20stdio-6f42c1?style=flat-square" alt="MCP 2026-07-28 stdio" />
  <img src="https://img.shields.io/badge/Tests-18%20passing-success?style=flat-square" alt="18 tests passing" />
</p>

**A zero-dependency, single-file Python code graph and MCP (`2026-07-28`) stdio server built for AI coding agents.**  
Powered strictly by Python's built-in `ast` and `sqlite3` (`296` counted lines under the Code Olympics Winter Championship 2026 Sprint cap), `pyndex.py` replaces blind `grep` loops and full-file reads with exact symbol slices, call graphs, and blast-radius queries—tagging every edge honestly as `exact`, `candidate`, or `external`.

---

## What It Does

Instead of reading entire 500-line modules to find a function's callers or signature, an agent uses three focused primitives (available via CLI or MCP):

| Command | MCP Tool | What It Gives the Agent | Why It Matters |
| :--- | :--- | :--- | :--- |
| `pyndex.py map` | `repo_map` | Degree-ranked skeleton of files, classes, functions, and line ranges | Instant architectural orientation without reading whole files |
| `pyndex.py read X --neighbors` | `repo_read` | Exact source lines of `X` plus 1-hop **callers** and **callees** | Inspects only the target symbol and its immediate neighborhood |
| `pyndex.py impact X --depth N` | `repo_impact` | Cycle-safe multi-hop upstream callers tagged `[exact]` or `[candidate]` | Shows what breaks if `X` changes before editing |

### How It Works

```mermaid
graph LR
    A[CLI or MCP stdio] --> B[Incremental SQLite Sync]
    B --> C[AST Symbol and Call Extractor]
    C --> D[Edge Resolver]
    D -->|exact| E[Graph Query Engine]
    D -->|candidate| E
    D -->|external| E
    E --> F[Line Slice or Impact Report]
```

---

## Real Benefits (Measured Benchmarks)

We evaluated `pyndex.py` with both a **deterministic 60-symbol benchmark** across 6 pinned open-source repositories (`tests/benchmark_suite.py`) and a **live 7-repo head-to-head agent A/B study** (`benchmark/01..08`):

| Benchmark | What Was Measured | Key Result | Report |
| :--- | :--- | :--- | :--- |
| **60-Symbol Targeted Suite**<br>(`requests`, `click`, `httpx`, `rich`, `pytest`, `flask`) | `read --neighbors` vs `±15`-line grep (**B1**) | **84.8% fewer chars** (median), **0/60** losses | [benchmarks/RESULTS.md](benchmarks/RESULTS.md) |
| **60-Symbol Targeted Suite** | `impact --depth 2` vs `±15`-line grep (**B1**) | **99.0% fewer chars** (median), **0/60** losses | [benchmarks/RESULTS.md](benchmarks/RESULTS.md) |
| **60-Symbol Targeted Suite** | Depth-1 caller quality vs AST proxy | **78.4% recall**, **93.3% precision** (all) | [benchmarks/RESULTS.md](benchmarks/RESULTS.md) |
| **Scale & Indexing Speed** | Cold / warm index (`6.4k–40k` LOC, plus `django` `166.7k` LOC) | **0.12s–1.12s** cold (`django`: **27.6s** cold) | [benchmarks/RESULTS.md](benchmarks/RESULTS.md) |
| **Live 7-Repo Agent A/B** | Open-ended repo analysis + bug hunting (Pyndex vs Standard agent) | **-85.4% `read_file` calls** (`3.0` vs `20.6`/repo), **-11.9%** output lines | [benchmark/08-benchmark-recap.md](benchmark/08-benchmark-recap.md) |

> **Honest trade-off:** On targeted symbol/impact tasks (`T1`/`T2`), `pyndex` cuts output size by **85–99%**. On open-ended whole-repo bug hunts (`benchmark/08-benchmark-recap.md`), the Pyndex agent took more CLI turns (`48.7` vs `28.4`) and emitted `+13.4%` more raw characters—mainly because staying under the 300-line Sprint cap required dropping `>60`-line class outlining and `@overload` filtering, and dynamic `.method()` calls fan out as `[candidate]`.

---

## Try It in 10 Seconds

Zero installation—clone and run `pyndex.py` on this repository itself:

```bash
git clone https://github.com/vishnunandan555/pyndex-lite.git
cd pyndex-lite

python3 pyndex.py map . --top 4
python3 pyndex.py impact resolve_edges --depth 2
python3 pyndex.py read resolve_edges --neighbors
```

Real output on a clean clone:

```text
pyndex.py (1 symbols)
  L131-167 [func] sync_repo(root: Path) -> sqlite3.Connection (deg=42)
sprint_count.py (1 symbols)
  L116-158 [func] main() (deg=50)
tests/benchmark_suite.py (1 symbols)
  L268-406 [func] run_suite(include_optional: bool=True) -> None (deg=110)
tests/test_pyndex.py (1 symbols)
  L362-440 [method] test_mcp_protocol_lifecycle_and_errors(self) -> None (deg=39)

Impact for pyndex.resolve_edges (pyndex.py:73) [depth<=2]:
  - [exact] pyndex.sync_repo (pyndex.py:165)
    - [exact] pyndex.run_query (pyndex.py:266)
    - [exact] tests.test_pyndex.TestEdgeResolver._edges_for (tests/test_pyndex.py:99)
```

`read resolve_edges --neighbors` prints lines `73-128` of `pyndex.py` plus:

```text
Callers (1):
  <- pyndex.sync_repo (pyndex.py:165) [exact]
Callees (15):
  -> conn.execute (:76) [external]
  ...
  -> pyndex.resolve_edges.resolve_one (pyndex.py:121) [exact]
  ...
```

---

## Install & Connect via MCP

Python **3.10+** stdlib only—no `pip install`, no external binaries, no daemons:

```bash
# Optional: put `pyndex` on your PATH to run against any repo
chmod +x pyndex.py
ln -s "$PWD/pyndex.py" ~/.local/bin/pyndex
```

Add `pyndex` to your agent's `mcp_config.json` using an **absolute** path to the target repository (exposes `repo_map`, `repo_read`, and `repo_impact`). Both MCP `2026-07-28` (`server/discover`) and legacy `initialize` (`protocolVersion: "2025-11-25"`) are supported, verified with our scripted stdio client and `@modelcontextprotocol/inspector --cli`:

```json
{
  "mcpServers": {
    "pyndex": {
      "command": "python3",
      "args": ["/abs/path/to/pyndex-lite/pyndex.py", "mcp", "/abs/path/to/repo"]
    }
  }
}
```

### CLI Reference

Every query command auto-syncs the SQLite graph (`.pyndex.db`, or `/tmp/pyndex_<hash>.db` on read-only/corrupt-DB targets) and supports `--json`. Example commands against the pinned `psf/requests` checkout (`.bench/requests/src/requests`):

```bash
# 1. Architectural skeleton ranked by graph degree
python3 pyndex.py map .bench/requests/src/requests --top 15

# 2. Read exact symbol lines + 1-hop callers/callees
python3 pyndex.py read Session.resolve_redirects --dir .bench/requests/src/requests --neighbors

# 3. Cycle-safe multi-hop upstream blast radius ([exact] vs [candidate])
python3 pyndex.py impact Session.request --dir .bench/requests/src/requests --depth 3

# 4. Run stateless MCP 2026-07-28 stdio server
python3 pyndex.py mcp /abs/path/to/repo
```

---

## Architecture & Related Tools

* **Single-File Core (`pyndex.py`):** Fits under the 300-line Sprint cap (`296 / 300` counted lines) with zero third-party dependencies.
* **Lazy `(mtime_ns, size)` Auto-Sync:** Re-parses only modified or new `.py` files, prunes deleted files via `ON DELETE CASCADE`, and logs `SyntaxError`/`UnicodeDecodeError` per file without crashing.
* **Honest Edge Confidence:**
  * `exact` — `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports (including 1-level re-exports) & aliases, or same-file definitions.
  * `candidate` — dynamic attribute calls (`obj.method()`) fanned out across up to 8 non-self repo matches.
  * `external` — not resolved to an indexed repo symbol (stdlib, third-party, builtins, or an unresolved repo call; `dst_id = NULL`).
* **Cycle-Safe Recursive CTE:** `impact` tracks visited symbol IDs (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion always terminate cleanly.

**Related tools:** Unlike multi-file or third-party-dependency graph tools (`graphlens-mcp`, `cgraphy`, and the *RepoGraph* paper), `pyndex-lite` is stdlib-only, one file, and 296 counted lines.

---

## Reproduce Verification & Benchmarks

```bash
# Verify <= 300 counted lines (0 external deps)
python3 sprint_count.py

# Run full test suite (18 tests: hostile inputs, cycles, re-exports, nested calls, src/ layout, super(), live MCP)
python3 -m unittest discover -s tests -v

# Fetch the 7 pinned benchmark repos into .bench/ and run the 60-symbol + Django suite
python3 tests/benchmark_suite.py --fetch
python3 tests/benchmark_suite.py
```

---

## Known Limits

* **Module-level, class-body, decorator, and default-arg calls not tracked:** Only calls inside function/method bodies are indexed as edges; top-level script calls, class-body statements, decorators, and default-argument expressions are not tracked.
* **One-level re-exports only:** Re-exports (`from pkg import f` where `pkg/__init__.py` imports `f`) resolve one hop only; deeper chains fall back to `external`.
* **Dynamic calls are `candidate`:** Attribute calls on variables (`obj.method()`) are tagged `candidate` across matching repo symbols; dynamic dispatch (`getattr`, monkey-patching, runtime closures, `import *`) cannot be resolved statically.
* **Defs in `if`/`try` blocks not indexed:** Definitions nested inside module-level `if` or `try` blocks are not extracted.
* **Module names are relative to the scanned directory:** A single leading `src/` path component is stripped automatically (`src/pkg/mod.py` → `pkg.mod`), but non-standard package roots should be scanned directly.
* **Hidden `.pyndex.db` in scanned repo:** Scanning a writable repository creates a hidden `.pyndex.db` SQLite cache inside it (falling back to `/tmp/pyndex_<hash>.db` on read-only or corrupt-DB targets).

---

## AI Tool Usage Disclosure

* **Tools used:** Antigravity coding agent (planning, writing `pyndex.py`, `tests/test_pyndex.py`, `tests/benchmark.py`, `tests/benchmark_suite.py`, `benchmark/` reports, `benchmarks/RESULTS.md`, and `README.md`; running the 7-repo live A/B benchmark study; and refactoring within the 300-line Sprint cap).
* **Reviewed by the author:** Architecture decisions, edge-confidence semantics (`exact`/`candidate`/`external`), Sprint line-budget cuts, benchmark methodology and caveats, and all final code and test outputs.
