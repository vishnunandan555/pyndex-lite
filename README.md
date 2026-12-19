# pyndex-lite

> **Event:** Code Olympics Winter Championship 2026 · **Discipline:** **Sprint** (`295 / 300` counted lines, Python 3.10+ stdlib only)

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

Add to your agent's `mcp_config.json` (exposes `repo_map`, `repo_read`, and `repo_impact`):

```json
{
  "mcpServers": {
    "pyndex": {
      "command": "python3",
      "args": ["/path/to/pyndex-lite/pyndex.py", "mcp", "."]
    }
  }
}
```

---

## CLI Usage

Every query command auto-syncs the SQLite graph (`.pyndex.db`, or `/tmp/pyndex_<hash>.db` on read-only targets) and supports `--json`:

```bash
# 1. Architectural skeleton ranked by graph degree
python3 pyndex.py map /path/to/repo --top 15

# 2. Read exact symbol lines + 1-hop callers/callees
python3 pyndex.py read Session.resolve_redirects --dir /path/to/repo --neighbors

# 3. Cycle-safe multi-hop upstream blast radius ([exact] vs [candidate])
python3 pyndex.py impact Session.request --dir /path/to/repo --depth 3

# 4. Run stateless MCP 2026-07-28 stdio server
python3 pyndex.py mcp /path/to/repo
```

---

## Key Design Decisions

* **Single-File Core (`pyndex.py`):** Eliminates import boilerplate and fits cleanly under the 300-line Sprint cap (`295 / 300`).
* **Lazy `(mtime_ns, size)` Auto-Sync:** Re-parses only modified/new `.py` files, prunes deleted files via `ON DELETE CASCADE`, and records `SyntaxError`/`UnicodeDecodeError` per file without crashing.
* **Honest Edge Confidence:**
  * `exact` — `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports (including re-exports) & aliases, or same-file definitions.
  * `candidate` — dynamic attribute calls (`obj.method()`) fanned out across up to 8 non-self repo matches.
  * `external` — stdlib, builtins, or third-party calls (`dst_id = NULL`).
* **Cycle-Safe Recursive CTE:** `impact` tracks visited symbol IDs (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion always terminate cleanly.

---

## Verification & Reproducible Benchmarks

Built under the **Code Olympics Winter Championship 2026 — Sprint** ruleset (≤ 300 counted lines, ≤ 120 chars/line, Python stdlib only; `tests/`, `README.md`, comments, and docstrings are free):

```bash
# Verify <= 300 counted lines
python3 sprint_count.py

# Run full test suite (17 tests: hostile inputs, cycles, re-exports, nested calls, super(), live MCP)
python3 -m unittest discover -s tests -v

# Run the built-in benchmark on the offline fixture (0 Sprint lines)
python3 tests/benchmark.py

# Benchmark pyndex vs. targeted grep + +/-15-line context reads on any Python repo
python3 tests/benchmark.py --dir /path/to/requests/src/requests --symbol Session.request
python3 tests/benchmark.py --dir /path/to/click/src/click --symbol Command.invoke
```

Measured `tests/benchmark.py` results on real repositories:
* **`psf/requests` (`Session.request`):** `10,509` vs `90,677` chars (**+88.4% context reduction** in `0.120s`)
* **`pallets/click` (`Command.invoke`):** `4,975` vs `32,090` chars (**+84.5% context reduction** in `0.156s`)
*(Note: on tiny 4-file repos like `tests/fixtures/sample_app`, `map`+`impact`+`read` metadata is ~1.2k chars vs ~0.6k raw; `pyndex` shines on real multi-file codebases.)*

---

## Known limits

* **Module-level calls not tracked:** Only calls inside function/method bodies are indexed as edges; top-level script calls are not tracked.
* **Dynamic calls are `candidate`:** Attribute calls on variables (`obj.method()`) are tagged `candidate` across matching repo symbols; dynamic dispatch (`getattr`, monkey-patching, runtime closures, `import *`) cannot be resolved statically.
* **Defs in `if`/`try` blocks not indexed:** Definitions nested inside module-level `if` or `try` blocks are not extracted.
* **Hidden `.pyndex.db` in scanned repo:** Scanning a writable repository creates a hidden `.pyndex.db` SQLite cache inside it (falling back to `/tmp/pyndex_<hash>.db` on read-only or corrupt-DB targets).

---

## AI Tool Usage Disclosure

*Built with AI coding assistance for planning, implementation, real-repo A/B benchmarking, refactoring under the 300-line Sprint cap, and test generation; all architecture decisions, edge-confidence semantics, and final code were reviewed and verified by the author.*
