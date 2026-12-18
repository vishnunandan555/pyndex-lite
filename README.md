# pyndex-lite

> **Event:** Code Olympics Winter Championship 2026  
> **Discipline:** **Sprint** (max 300 counted lines, Python 3 standard library only)  
> **Build Window:** Friday 18 Dec 2026, 18:00 UTC → Monday 21 Dec 2026, 18:00 UTC

A zero-dependency, single-file Python code graph & MCP (`2026-07-28`) stdio server powered by Python's built-in `ast` and `sqlite3`.

Instead of forcing AI agents to do blind `grep` searches and full-file reads, `pyndex-lite` builds a lazy-synced symbol and call graph with **honest static resolution**—explicitly tagging every edge as `exact`, `candidate`, or `external`.

---

## Hackathon Rules & Sprint Constraints

This project is built under the **Code Olympics Winter Championship 2026 — Sprint** ruleset:

1. **300-Line Hard Ceiling:** `python3 sprint_count.py` must report **≤ 300 counted lines** across all non-test source files.
2. **120-Character Line Limit:** Lines longer than 120 characters count as `ceil(len / 120)` lines.
3. **Standard Library Only:** Zero third-party packages, zero vendored code, and zero external config/rule files performing program logic.
4. **What Counts vs. What Is Free:**
   * **Counted:** Non-blank, non-comment lines of source code (including lines inside multi-line SQL strings).
   * **Free (0 Sprint lines):** Tests (`tests/`, `test_*.py`), `README.md`, `.gitignore`, Python docstrings, and comments. `sprint_count.py` excludes itself.
5. **Explainability & AI Disclosure:** Every line of code must be explainable by the author, and AI tool usage must be documented transparently.

---

## Planned Architecture & Surface

* **Single-file core (`pyndex.py`):**
  * **SQLite Schema:** `files`, `symbols`, and `edges` tables with `ON DELETE CASCADE`.
  * **Lazy Auto-Sync:** Compares `(mtime_ns, size)` on every query, prunes deleted files, and re-parses only modified/new `.py` files (recording `SyntaxError`/`UnicodeDecodeError` safely without crashing).
  * **Honest Edge Resolution:**
    * `exact`: Enclosing scope, `self.`/`cls.` (including inherited parents), explicit imports/aliases, or same-file definitions.
    * `candidate`: Dynamic attribute calls (e.g. `obj.save()`) where receiver type is statically unknown.
    * `external`: Stdlib or third-party calls (`dst_id = NULL`).
  * **CLI Commands** (all support `--json`):
    * `map [DIR] [--top N]` — Architectural skeleton ranked by graph degree.
    * `read SYMBOL [--neighbors]` — Exact `start_line..end_line` slice from disk (plus 1-hop callers/callees).
    * `impact SYMBOL [--depth N] [--exact-only]` — Cycle-safe upstream blast-radius tree via Recursive CTE.
    * `diff-impact [--depth N]` — Maps `git diff --unified=0` hunks to enclosing symbols and runs `impact`.
    * `mcp [DIR]` — Stateless MCP `2026-07-28` JSON-RPC 2.0 server over `stdin`/`stdout` (`server/discover`, `tools/list`, `tools/call`).

---

## Verification Commands

```bash
# Check Sprint line budget (must be <= 300)
python3 sprint_count.py

# Run full test suite (once tests/ is added)
python3 -m unittest discover -s tests -v
```

---

## Known Limitations

* Static Python AST analysis only—dynamic dispatch (`getattr`, monkey-patching, runtime-generated attributes) cannot be resolved statically and is either tagged `candidate` or left `external`.
* Single-language scope (Python 3).

---

## AI Tool Usage Disclosure

*Built with AI coding assistance for planning, implementation, and test generation; all architecture decisions, line-budget tradeoffs, and final code are reviewed and verified by the author.*
