# pyndex-lite

> **Event:** Code Olympics Winter Championship 2026 · **Discipline:** **Sprint** (`296 / 300` counted lines, Python 3.10+ stdlib only)

A zero-dependency, single-file Python code graph & MCP (`2026-07-28`) stdio server built for **AI coding agents**, powered by Python's built-in `ast` and `sqlite3`.

Instead of forcing agents into blind `grep` loops and 500-line file reads, `pyndex.py` maintains a lazy-synced symbol & call graph and tags every edge honestly as `exact`, `candidate`, or `external`.

---

## Install & Setup

Zero packages to install—only **Python 3.10+** is required.

```bash
git clone https://github.com/vishnunandan555/pyndex-lite.git
cd pyndex-lite

# Optional: put `pyndex` on your PATH to run against any repo
chmod +x pyndex.py
ln -s "$PWD/pyndex.py" ~/.local/bin/pyndex
```

### Connect as an MCP `2026-07-28` Server

Add to your agent's `mcp_config.json` using an **absolute** path to the target repository (exposes `repo_map`, `repo_read`, and `repo_impact`). Legacy `initialize` (`protocolVersion: "2025-11-25"`) is also supported alongside `server/discover`, though tested only with a scripted stdio client:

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

---

## Try It in 10 Seconds

Run `pyndex.py` on this repository itself (no setup required):

```bash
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
tests/test_pyndex.py (2 symbols)
  L16-21 [func] run_cli(*args: str) -> tuple[int, str] (deg=26)
  L349-427 [method] test_mcp_protocol_lifecycle_and_errors(self) -> None (deg=39)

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

## CLI Usage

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

## Key Design Decisions

* **Single-File Core (`pyndex.py`):** Eliminates import boilerplate and fits cleanly under the 300-line Sprint cap (`296 / 300`).
* **Lazy `(mtime_ns, size)` Auto-Sync:** Re-parses only modified/new `.py` files, prunes deleted files via `ON DELETE CASCADE`, and records `SyntaxError`/`UnicodeDecodeError` per file without crashing.
* **Honest Edge Confidence:**
  * `exact` — `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports (including 1-level re-exports) & aliases, or same-file definitions.
  * `candidate` — dynamic attribute calls (`obj.method()`) fanned out across up to 8 non-self repo matches.
  * `external` — not resolved to an indexed repo symbol (stdlib, third-party, builtins, or an unresolved repo call; `dst_id = NULL`).
* **Cycle-Safe Recursive CTE:** `impact` tracks visited symbol IDs (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion always terminate cleanly.

**Related tools:** Unlike multi-file or third-party-dependency graph tools (`graphlens-mcp`, `cgraphy`, and the *RepoGraph* paper), `pyndex-lite` is stdlib-only, one file, and 296 counted lines.

---

## Verification & Reproducible Benchmarks

Built under the **Code Olympics Winter Championship 2026 — Sprint** ruleset (≤ 300 counted lines, ≤ 120 chars/line, Python stdlib only; `tests/`, `README.md`, comments, and docstrings are free):

```bash
# Verify <= 300 counted lines
python3 sprint_count.py

# Run full test suite (18 tests: hostile inputs, cycles, re-exports, nested calls, src/ layout, super(), live MCP)
python3 -m unittest discover -s tests -v

# Run the built-in benchmark on the offline fixture (0 Sprint lines)
python3 tests/benchmark.py

# Fetch pinned benchmark targets (numbers below depend on these exact commits)
git clone --no-checkout https://github.com/psf/requests.git .bench/requests && git -C .bench/requests fetch --depth 1 origin 76dfda3dbbe33933fa68700320ad889a3b97aa6a && git -C .bench/requests checkout 76dfda3dbbe33933fa68700320ad889a3b97aa6a
git clone --no-checkout https://github.com/pallets/click.git .bench/click && git -C .bench/click fetch --depth 1 origin 656c391b60c93f2cb052967f7e9c66a8d678900d && git -C .bench/click checkout 656c391b60c93f2cb052967f7e9c66a8d678900d

# Benchmark pyndex vs. grep with +/-15 lines context
python3 tests/benchmark.py --dir .bench/requests/src/requests --symbol Session.request
python3 tests/benchmark.py --dir .bench/click/src/click --symbol Command.invoke
```

Measured `tests/benchmark.py` results (numbers depend on the pinned commits above):
* **`psf/requests` (`76dfda3`, `Session.request`):** `9,820` vs `90,677` chars (**89.2% fewer characters**, `0.108s` vs `0.004s`)
* **`pallets/click` (`656c391`, `Command.invoke`):** `4,542` vs `32,090` chars (**85.8% fewer characters**, `0.135s` vs `0.007s`)
* **`tests/fixtures/sample_app` (`verify_token`):** `1,122` vs `578` chars (**94.1% more characters**, `0.101s` vs `0.000s`)

Benchmark caveats:
* The baseline is `grep` (`\b<short_symbol>\b`) with `±15` lines of context per hit.
* It measures output size, not answer quality.
* `pyndex` also returns callers/callees that `grep` cannot.
* `pyndex` is slower in wall time because it indexes first.
* `pyndex` is larger on tiny repos because of fixed CLI formatting overhead.

---

## Known limits

* **Module-level, class-body, decorator, and default-arg calls not tracked:** Only calls inside function/method bodies are indexed as edges; top-level script calls, class-body statements, decorators, and default-argument expressions are not tracked.
* **One-level re-exports only:** Re-exports (`from pkg import f` where `pkg/__init__.py` imports `f`) resolve one hop only; deeper chains fall back to `external`.
* **Dynamic calls are `candidate`:** Attribute calls on variables (`obj.method()`) are tagged `candidate` across matching repo symbols; dynamic dispatch (`getattr`, monkey-patching, runtime closures, `import *`) cannot be resolved statically.
* **Defs in `if`/`try` blocks not indexed:** Definitions nested inside module-level `if` or `try` blocks are not extracted.
* **Module names are relative to the scanned directory:** A single leading `src/` path component is stripped automatically (`src/pkg/mod.py` → `pkg.mod`), but non-standard package roots should be scanned directly.
* **Hidden `.pyndex.db` in scanned repo:** Scanning a writable repository creates a hidden `.pyndex.db` SQLite cache inside it (falling back to `/tmp/pyndex_<hash>.db` on read-only or corrupt-DB targets).

---

## AI Tool Usage Disclosure

* **Tools used:** Antigravity coding agent (planning, writing `pyndex.py`, `tests/test_pyndex.py`, `tests/benchmark.py`, and `README.md`, running head-to-head A/B comparisons on `requests` and `click`, and refactoring within the 300-line Sprint cap).
* **Reviewed by the author:** Architecture decisions, edge-confidence semantics (`exact`/`candidate`/`external`), Sprint line-budget cuts, benchmark methodology and caveats, and all final code and test outputs.
