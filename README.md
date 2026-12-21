# pyndex-lite

<p align="left">
  <img src="https://img.shields.io/badge/Code%20Olympics-Discipline%3A%20Sprint-0969da?style=flat-square" alt="Discipline: Sprint" />
  <img src="https://img.shields.io/badge/Sprint-297%20%2F%20300%20lines-brightgreen?style=flat-square" alt="Sprint 297/300 lines" />
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+ stdlib only" />
  <img src="https://img.shields.io/badge/MCP-2026--07--28%20stdio-6f42c1?style=flat-square" alt="MCP 2026-07-28 stdio" />
  <img src="https://img.shields.io/badge/Tests-19%20passing-success?style=flat-square" alt="19 tests passing" />
  <a href="https://youtu.be/xVy7hCUFfe4"><img src="https://img.shields.io/badge/Demo%20Video-YouTube-FF0000?style=flat-square&logo=youtube&logoColor=white" alt="Demo Video on YouTube" /></a>
</p>

![pyndex-lite: Give your agent the call graph](docs/pyndex-hero.jpg)

**Code Olympics Winter Championship 2026 · Discipline: Sprint**  
**A zero-dependency, single-file Python code graph and MCP (`2026-07-28`) stdio server built for AI coding agents.**  
Powered strictly by Python's built-in `ast` and `sqlite3` (`297` counted lines under the 300-line Sprint cap), `pyndex.py` replaces blind text searches and 500-line file dumps with exact symbol slices, call graphs, and cycle-safe blast-radius queries.

[Demo Video](https://youtu.be/xVy7hCUFfe4) · [What It Does](#what-it-does) · [Benchmarks](#real-benefits--measured-benchmarks) · [10-Second Quickstart](#try-it-in-10-seconds) · [Full Reference](DOCUMENTATION.md) · [MCP & CLI](#install--connect-via-mcp) · [Known Limits](#known-limits) · [AI Tool Usage Disclosure](#ai-tool-usage-disclosure)

---

## Why `pyndex-lite`?

When an AI coding agent explores an unfamiliar Python repository with text search (`grep` + `read_file`), common method names like `.get()`, `.request()`, or `.invoke()` return dozens of false-positive hits and force the agent to load thousands of surrounding lines into context.

`pyndex.py` indexes the repository once into a local SQLite call graph (`.pyndex.db`), keeps it lazily up to date via `(mtime_ns, size)`, and tags every dependency honestly as **`exact`**, **`candidate`**, or **`external`**, all in one self-contained Python file with zero packages to install.

---

## What It Does

Three focused tools exposed over both the **CLI** and **MCP stdio**:

| CLI Command | MCP Tool | Output | Why Agents Use It |
| :--- | :--- | :--- | :--- |
| `pyndex.py map` | `repo_map` | Degree-ranked skeleton of files, classes, functions, signatures, and line ranges | Instant architectural orientation without opening whole files |
| `pyndex.py read X --neighbors` | `repo_read` | Exact source slice for `X` + 1-hop **callers** and **callees** | Inspects only the target definition and its immediate neighborhood |
| `pyndex.py impact X --depth N` | `repo_impact` | Cycle-safe recursive upstream callers tagged `[exact]` or `[candidate]` | Maps multi-hop blast radius before refactoring or fixing bugs |

### How It Works

![pyndex-lite architecture](docs/architecture.svg)

---

## Real Benefits & Measured Benchmarks

We evaluated `pyndex.py` across **7 repositories** using two complementary benchmarks:
1. **Deterministic 60-Symbol Suite (`tests/benchmark_suite.py`):** Compares `pyndex` against pure-Python regex word searches (`\bX\b`) with merged `±15`-line context windows (**B1**) and whole-file reads (**B2**) across **60** randomly sampled symbols (`random.Random(2026)`, 10 per repo) in 6 pinned open-source repositories, plus `django` (`909` files, `166.7k` LOC) for scale.
2. **Live Two-Agent A/B Study (`benchmark/01..08`):** Spins up two coding agents per repo (Pyndex vs. standard tools) on **7** repositories for open-ended architecture analysis and bug hunting, measured directly from full agent transcripts.

![Benchmark highlights](docs/benchmark-chart.svg)

### 60-Symbol Deterministic Suite ([benchmarks/RESULTS.md](benchmarks/RESULTS.md))

| Repo (Pinned Commit) | Files | LOC | Cold / Warm Index | `read --neighbors` vs B1 (med) | `impact --depth 2` vs B1 (med) | Losses vs B1 | Depth-1 Recall / Prec (All) |
| :--- | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`psf/requests`** (`76dfda3`) | 19 | 6,394 | `0.118s` / `0.050s` | **74.8%** | **98.5%** | `0/10` | `93.3%` / `100.0%` |
| **`pallets/click`** (`656c391`) | 17 | 12,491 | `0.199s` / `0.082s` | **86.5%** | **98.3%** | `0/10` | `88.7%` / `100.0%` |
| **`encode/httpx`** (`e347fb5`) | 23 | 8,827 | `0.168s` / `0.080s` | **86.0%** | **99.0%** | `0/10` | `82.0%` / `90.0%` |
| **`Textualize/rich`** (`7d14833`) | 100 | 38,348 | `0.488s` / `0.200s` | **82.7%** | **99.5%** | `0/10` | `82.5%` / `90.0%` |
| **`pytest-dev/pytest`** (`eb4ba9c`) | 78 | 40,189 | `1.147s` / `0.768s` | **87.7%** | **99.4%** | `0/10` | `47.9%` / `90.0%` *(hooks)* |
| **`pallets/flask`** (`49943b5`) | 24 | 9,566 | `0.142s` / `0.061s` | **81.9%** | **99.3%** | `0/10` | `76.1%` / `90.0%` |
| **`django/django`** (`75c3564`, stress) | 909 | 166,718 | `28.905s` / `26.929s` | n/a | n/a | n/a | n/a |
| **Overall (60 symbols)** | **261** | **115,815** | **`0.12s-1.15s` cold** | **84.8%** *(98.6% vs B2)* | **99.0%** *(99.9% vs B2)* | **0/60 (0%)** | **78.4% / 93.3%** |

### Live 7-Repo Agent A/B Study ([benchmark/08-benchmark-recap.md](benchmark/08-benchmark-recap.md))

* **85.4% fewer raw `read_file` calls:** `3.00` vs `20.57` per repo (`21` vs `144` total across `pyndex-lite`, `requests`, `click`, `flask`, `httpx`, `rich`, `pytest`).
* **11.9% fewer inspected output lines:** `2,756` vs `3,130` lines per repo (`19,295` vs `21,912` total).
* **Complementary bug discovery:** Pyndex-guided traversal uncovered graph-discovered issues missed by standard exploration (`50` vs `54` total bugs found with low overlap).
* **Honest trade-off on open-ended whole-repo audits:** While targeted tasks (`T1`/`T2`) save **85–99%** context with `0/60` losses, open-ended whole-repo bug hunts took more CLI turns (`48.7` vs `28.4`) and printed `+13.4%` more raw characters (`135.7k` vs `119.7k`), mainly because staying under the 300-line Sprint cap meant dropping `>60`-line class outlines and `@overload` filtering, and dynamic `.method()` calls fan out as `[candidate]`.

### What this means

In practice, when an agent knows which symbol or change it is investigating, `pyndex` cuts the context fed into the model by roughly **85–99%** (and cuts raw file reads by **85.4%**), saving substantial token cost on targeted navigation and blast-radius checks. On broad, open-ended whole-repo audits, those savings shrink or reverse (`+13.4%` output chars / `+19.1%` total LLM tokens across our 7-repo test) because of extra CLI turns, `[candidate]` noise on common method names, and Sprint's 300-line cuts, so `pyndex` works best as a fast structural navigator paired with targeted `Class.method` slices rather than a replacement for every read.

---

## Try It in 10 Seconds

Zero installation: clone and run `pyndex.py` on this repository itself:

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
  L134-174 [func] sync_repo(root: Path) -> sqlite3.Connection (deg=37)
sprint_count.py (1 symbols)
  L116-158 [func] main() (deg=44)
tests/benchmark_suite.py (1 symbols)
  L268-406 [func] run_suite(include_optional: bool=True) -> None (deg=105)
tests/test_pyndex.py (1 symbols)
  L385-472 [method] test_mcp_protocol_lifecycle_and_errors(self) -> None (deg=39)

Impact for pyndex.resolve_edges (pyndex.py:73) [depth<=2]:
  - [exact] pyndex.sync_repo (pyndex.py:172)
    - [exact] pyndex.run_query (pyndex.py:273)
    - [exact] tests.test_pyndex.TestEdgeResolver._edges_for (tests/test_pyndex.py:99)
```

`read resolve_edges --neighbors` prints lines `73-131` of `pyndex.py` plus:

```text
Callers (1):
  <- pyndex.sync_repo (pyndex.py:172) [exact]
Callees (13):
  -> conn.execute (:76) [external]
  ...
  -> pyndex.resolve_edges.resolve_one (pyndex.py:124) [exact]
  ...
```

---

## Install & Connect via MCP

Python **3.10+** stdlib only: no `pip install`, no external binaries, no background daemon:

```bash
# Optional: expose `pyndex` on PATH to query any repository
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

Every query command auto-syncs `.pyndex.db` (or `/tmp/pyndex_<hash>.db` on read-only/corrupt-DB targets) and supports `--json`. The `.bench/requests/...` commands below assume you first ran `python3 tests/benchmark_suite.py --fetch` (`.bench/` is skipped automatically when running `map .`):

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

## Design Decisions & Related Tools

* **Single-File Core (`pyndex.py`):** Fits cleanly under the 300-line Sprint cap (`297 / 300` counted lines) with zero third-party dependencies.
* **Lazy `(mtime_ns, size)` Auto-Sync:** Re-parses only modified or new `.py` files, prunes deleted files via `ON DELETE CASCADE`, and logs `SyntaxError`/`UnicodeDecodeError` per file without crashing.
* **Honest Edge Confidence:**
  * `exact`: `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports (including 1-level re-exports) & aliases, or same-file definitions.
  * `candidate`: dynamic attribute calls (`obj.method()`) fanned out across up to 8 non-self repo matches.
  * `external`: not resolved to an indexed repo symbol (stdlib, third-party, builtins, or an unresolved repo call; `dst_id = NULL`).
* **Cycle-Safe Recursive CTE:** `impact` tracks visited symbol IDs (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion always terminate cleanly.

**Related tools:** Unlike multi-file or third-party-dependency graph tools (`graphlens-mcp`, `cgraphy`, and the *RepoGraph* paper), `pyndex-lite` is stdlib-only, one file, and 297 counted lines.

---

## Reproduce Verification & Benchmarks

```bash
# Verify <= 300 counted lines (0 external deps)
python3 sprint_count.py

# Run full test suite (19 tests: hostile inputs, cycles, re-exports, nested calls, src/ layout, super(), live MCP)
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

* **Tools used:** Antigravity coding agent (planning, writing `pyndex.py`, `tests/test_pyndex.py`, `tests/benchmark.py`, `tests/benchmark_suite.py`, `benchmark/` reports, `benchmarks/RESULTS.md`, `DOCUMENTATION.md`, and `README.md`; running the 7-repo live A/B benchmark study; and refactoring within the 300-line Sprint cap).
* **Reviewed by the author:** Architecture decisions, edge-confidence semantics (`exact`/`candidate`/`external`), Sprint line-budget cuts (`297 / 300`), benchmark methodology and caveats, and all final code and test outputs.
