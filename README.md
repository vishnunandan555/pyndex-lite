# pyndex-lite

> **Event:** Code Olympics Winter Championship 2026 · **Discipline:** **Sprint** (`299 / 300` counted lines, Python 3.10+ stdlib only)

A zero-dependency, single-file Python code graph & MCP (`2026-07-28`) stdio server built for **AI coding agents**, powered by Python's built-in `ast` and `sqlite3`.

Instead of forcing agents into blind `grep` loops and 500-line file reads, `pyndex.py` maintains a lazy-synced symbol & call graph and tags every edge honestly as `exact`, `candidate`, or `external`.

---

## Measured Agent Impact (Token & Context Reduction)

In head-to-head A/B tests, two independent coding agents solved identical architecture, 2-hop blast-radius, and lifecycle analysis tasks—one using standard `rg` + `read_file`, the other using `pyndex.py` only:

* **70–72% less context / token volume** (~4 chars/token): **`~31.3K` vs `~110.5K` chars** on `psf/requests`; **`~27.4K` vs `~91.4K` chars** on `pallets/click`
* **59–69% fewer tool calls:** **`10` vs `32`** on `requests`; **`12` vs `29`** on `click`
* **73–75% fewer lines inspected:** **`~751` vs `~3,018`** on `requests`; **`~605` vs `~2,240`** on `click`

| Repository | Mode | Tool Calls | Lines Inspected | Chars Inspected (~Tokens) | Accuracy |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **`psf/requests`** (`src/requests`) | Baseline (`rg` + `read_file`) | `32` | `~3,018` | `~110,500` (~27.6k tok) | Complete |
| | **`pyndex.py` only** | **`10` (-69%)** | **`~751` (-75%)** | **`~31,320` (-72%, ~7.8k tok)** | **Complete** |
| **`pallets/click`** (`17` files, `12,491` LOC) | Baseline (`rg` + `read_file`) | `29` | `~2,240` | `~91,400` (~22.9k tok) | Complete |
| | **`pyndex.py` only** | **`12` (-59%)** | **`~605` (-73%)** | **`~27,430` (-70%, ~6.9k tok)** | **Complete** |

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

# 2. Read exact symbol lines + 1-hop callers/callees (outlines classes >60 lines)
python3 pyndex.py read Session.resolve_redirects --dir /path/to/repo --neighbors

# 3. Cycle-safe multi-hop upstream blast radius ([exact] vs [candidate])
python3 pyndex.py impact Session.request --dir /path/to/repo --depth 3
python3 pyndex.py impact Session.request --dir /path/to/repo --exact-only

# 4. Run stateless MCP 2026-07-28 stdio server
python3 pyndex.py mcp /path/to/repo
```

---

## Key Design Decisions

* **Single-File Core (`pyndex.py`):** Eliminates import boilerplate and fits cleanly under the 300-line Sprint cap (`299 / 300`).
* **Lazy `(mtime_ns, size)` Auto-Sync:** Re-parses only modified/new `.py` files, prunes deleted files via `ON DELETE CASCADE`, skips `@typing.overload` stubs, and records `SyntaxError`/`UnicodeDecodeError` per file without crashing.
* **Honest Edge Confidence:**
  * `exact` — `self.`/`cls.`/`super().` across enclosing and inherited parent classes, enclosing scopes, explicit/relative imports & aliases, or same-file definitions.
  * `candidate` — dynamic attribute calls (`obj.method()`) fanned out across up to 8 non-self repo matches.
  * `external` — stdlib, builtins, or third-party calls (`dst_id = NULL`).
* **Large-Class Outline Protection:** `read` on classes >60 lines returns the class header plus a child-method line index instead of dumping hundreds of lines into agent context.
* **Cycle-Safe Recursive CTE:** `impact` tracks visited symbol IDs (`instr(v, ',' || src_id || ',') = 0`) so direct and mutual recursion always terminate cleanly.

---

## Verification & Reproducible Benchmarks

Built under the **Code Olympics Winter Championship 2026 — Sprint** ruleset (≤ 300 counted lines, ≤ 120 chars/line, Python stdlib only; `tests/`, `README.md`, comments, and docstrings are free):

```bash
# Verify <= 300 counted lines
python3 sprint_count.py

# Run full test suite (16 tests: hostile inputs, cycles, @overload, super(), live MCP)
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

## Known Limitations

* **Static Python AST only:** Dynamic dispatch (`getattr`, monkey-patching, runtime-returned closures, `import *`) cannot be resolved statically and is tagged `candidate` or `external`.
* **Candidate name collisions:** Common method names (e.g. `.get()`, `.invoke()`) can create `[candidate]` edges across unrelated classes; use `--exact-only` on `impact` for strict static paths.

---

## AI Tool Usage Disclosure

*Built with AI coding assistance for planning, implementation, real-repo A/B benchmarking, refactoring under the 300-line Sprint cap, and test generation; all architecture decisions, edge-confidence semantics, and final code were reviewed and verified by the author.*
