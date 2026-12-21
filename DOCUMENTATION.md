# pyndex-lite Documentation

Complete reference for `pyndex.py`: every CLI command, flag, JSON output format, symbol-resolution rule, edge-confidence tag, SQLite cache schema, and MCP stdio protocol handler.

---

## 1. Overview & Design Philosophy

`pyndex.py` is a single-file, zero-dependency Python 3.10+ code-graph indexer and MCP (`2026-07-28`) stdio server (`297` counted lines under the Sprint ruleset). It parses Python files using the standard library `ast` module, caches files/symbols/edges in SQLite (`.pyndex.db`), incrementally re-indexes only modified files, and answers three core questions for AI coding agents and developers:

1. **`map`**: What modules, classes, and functions exist, and which symbols are most connected?
2. **`read`**: What are the exact source lines of a symbol, who calls it, and what does it call?
3. **`impact`**: Which upstream symbols transitively depend on a symbol (up to `depth` hops)?

---

## 2. Installation & Requirements

- **Runtime:** Python 3.10+ standard library only (`argparse`, `ast`, `hashlib`, `json`, `os`, `sqlite3`, `sys`, `tempfile`, `pathlib`).
- **Setup:** No `pip install` or build step required.

```bash
git clone https://github.com/vishnunandan555/pyndex-lite.git
cd pyndex-lite

# Optional: add to PATH for global usage
chmod +x pyndex.py
ln -s "$PWD/pyndex.py" ~/.local/bin/pyndex
```

---

## 3. CLI Commands & Flags

All query commands (`map`, `read`, `impact`) accept `--json` to emit machine-readable JSON instead of human-readable text. Passing a nonexistent directory to any subcommand exits with status `2` via `argparse` (`pyndex: error: not a directory: ...`).

### 3.1 `map`: Architectural Skeleton

```bash
python3 pyndex.py map [dir] [--top N] [--json]
```

- **`dir`** (optional positional, default `.`): Target Python repository root directory.
- **`--top N`** (optional `int`): Return only the top `N` symbols ranked by total graph degree (`callers + callees + inheritance`), sorted back into `(file, start_line)` order for readability. Omit (or pass `<= 0`) to list all symbols.
- **`--json`**: Emit structured JSON (`files`, `symbols_by_file`, `total_symbols`).

**Example (text):**

```bash
python3 pyndex.py map tests/fixtures/sample_app --top 3
```

**Example (`--json`):**

```json
{
  "files": [
    {"path": "__init__.py", "module": "", "status": "ok"},
    {"path": "api.py", "module": "api", "status": "ok"},
    {"path": "auth.py", "module": "auth", "status": "ok"},
    {"path": "models.py", "module": "models", "status": "ok"},
    {"path": "service.py", "module": "service", "status": "ok"}
  ],
  "symbols_by_file": {
    "api.py": [
      {
        "id": 1,
        "file": "api.py",
        "qualname": "api.post_register",
        "name": "post_register",
        "kind": "func",
        "sig": "(token: str, email: str) -> dict",
        "doc": "",
        "start_line": 6,
        "end_line": 9,
        "degree": 2
      }
    ]
  },
  "total_symbols": 9
}
```

Files that fail to read or parse (e.g. `SyntaxError`, `UnicodeDecodeError`, `OSError`) still appear in `files` with `"status": "<ExceptionName>: <message>"` instead of crashing the indexer.

---

### 3.2 `read`: Exact Source Slice + 1-Hop Neighbors

```bash
python3 pyndex.py read <symbol> [--neighbors] [--dir DIR] [--json]
```

- **`symbol`** (required positional): Target symbol name (see [Section 4](#4-symbol-resolution-rules) for all supported forms).
- **`--neighbors`**: Also include 1-hop upstream **`Callers`** (`dst_id = symbol.id`) and downstream **`Callees`** (`src_id = symbol.id`), each tagged with line number and edge confidence.
- **`--dir DIR`** (default `.`): Repository root directory.
- **`--json`**: Emit structured JSON (`symbol`, `source`, and optionally `callers`, `callees`).

**Example (text):**

```bash
python3 pyndex.py read verify_token --dir tests/fixtures/sample_app --neighbors
```

**Example (`--json`):**

```json
{
  "symbol": {
    "id": 2,
    "file": "auth.py",
    "qualname": "auth.verify_token",
    "name": "verify_token",
    "kind": "func",
    "sig": "(token: str) -> dict",
    "doc": "",
    "start_line": 4,
    "end_line": 8
  },
  "source": "def verify_token(token: str) -> dict:\n    \"\"\"Decode and validate a bearer token.\"\"\"\n    if not token.startswith(\"tok_\"):\n        raise ValueError(\"invalid token\")\n    return {\"user\": token[4:]}",
  "callers": [
    {
      "qualname": "service.AccountService.register",
      "file": "service.py",
      "line": 9,
      "kind": "calls",
      "confidence": "exact"
    }
  ],
  "callees": [
    {
      "target": "token.startswith",
      "file": null,
      "line": 6,
      "kind": "calls",
      "confidence": "external"
    },
    {
      "target": "ValueError",
      "file": null,
      "line": 7,
      "kind": "calls",
      "confidence": "external"
    }
  ]
}
```

**Exit codes:** Returns `0` on success, `1` if the symbol is missing or ambiguous (printing candidate `matches` to help narrow down the query).

---

### 3.3 `impact`: Cycle-Safe Upstream Blast Radius

```bash
python3 pyndex.py impact <symbol> [--depth N] [--dir DIR] [--json]
```

- **`symbol`** (required positional): Target symbol whose upstream callers you want to trace.
- **`--depth N`** (default `3`): Maximum reverse-edge traversal depth.
- **`--dir DIR`** (default `.`): Repository root directory.
- **`--json`**: Emit structured JSON (`root`, `depth`, `impacted`).

**How cycles & confidence propagate:**
- Traversal uses a SQLite `WITH RECURSIVE` CTE tracking comma-delimited visited symbol IDs (`instr(c.v, ',' || e.src_id || ',') = 0`), so direct and mutual recursion always terminate cleanly.
- If a symbol is reachable by multiple paths, `MIN(c.d)` keeps its shortest hop distance.
- Path confidence degrades honestly: if any hop along the winning path is `candidate`, that caller is marked `candidate`; if a path exists via purely `exact` hops, it is marked `exact`.

**Example (`--json`):**

```json
{
  "root": {
    "id": 2,
    "file": "auth.py",
    "qualname": "auth.verify_token",
    "name": "verify_token",
    "kind": "func",
    "sig": "(token: str) -> dict",
    "doc": "",
    "start_line": 4,
    "end_line": 8
  },
  "depth": 2,
  "impacted": [
    {
      "id": 9,
      "qualname": "service.AccountService.register",
      "file": "service.py",
      "start_line": 8,
      "depth": 1,
      "via_line": 9,
      "confidence": "exact"
    },
    {
      "id": 1,
      "qualname": "api.post_register",
      "file": "api.py",
      "start_line": 6,
      "depth": 2,
      "via_line": 9,
      "confidence": "candidate"
    }
  ]
}
```

---

### 3.4 `mcp`: Stateless Stdio JSON-RPC 2.0 Server

```bash
python3 pyndex.py mcp [dir]
```

Runs a line-delimited JSON-RPC 2.0 server on `stdin`/`stdout` targeting `[dir]` (defaults to `.`; use an absolute path in MCP client configs). See [Section 6](#6-mcp-protocol-reference) for full method and schema details.

---

## 4. Symbol Resolution Rules

When you pass `<symbol>` to `read` or `impact`, `resolve_symbol()` tries four steps in order:

1. **Exact qualified name (`qualname`):** Matches e.g. `auth.verify_token`, `service.AccountService.register`, or nested `mod.outer.inner`.
2. **Short name or exact suffix (`name = ? OR substr(qualname, -length(?)) = ?` matching `.<target>`):**
   - Uses exact suffix matching (avoiding SQL `LIKE` wildcard matching on `_` and `%` in symbol names).
   - If **1** match exists (e.g. `verify_token` or `AccountService.register`), it resolves directly.
   - If **>1** matches exist, returns an `Ambiguous` error listing all matching `qualname`s with `file:start_line`.
3. **Inherited `Class.method` lookup:** If `<target>` contains `.` and matches no direct symbol, splits `cls_part, attr` and walks `inherits` edges recursively to find `ParentClass.attr`.
4. **Not found:** Returns `Symbol not found: <target>` (CLI exit code `1`, MCP `isError: true`).

---

## 5. AST Extraction, Edge Confidence & Incremental Cache

### 5.1 Module Naming & `src/` Layout Handling
- Files are indexed relative to the scanned directory (`__init__.py` maps to its parent package).
- If a file path starts with `src/` and has at least one more path component (e.g. `src/pkg/mod.py`), the leading `src/` component is stripped so its module becomes `pkg.mod`, matching standard Python imports.
- Directories skipped during walk (`SKIP_DIRS`): `.git`, `.bench`, `__pycache__`, `.venv`, `venv`, `node_modules`, `build`, `dist`. Symlinks are ignored to prevent traversal loops.

### 5.2 Edge Types & Confidence Tags

Every edge has `kind` (`calls` or `inherits`) and `confidence`:

| Confidence | Meaning | Resolution Order |
| :--- | :--- | :--- |
| **`exact`** | Statically unambiguous repo edge | 1. `self.` / `cls.` / `super().` inside methods walked via BFS over class inheritance `parents` (unchained attributes only)<br>2. Enclosing nested scopes (innermost first)<br>3. File `import` / `from ... import ...` aliases (including relative imports and 1-level barrel re-exports via `mod_imports`)<br>4. Same-module definitions (`<module>.<name>`) |
| **`candidate`** | Dynamic attribute call (`obj.method()`) | Fanned out across up to **8** repo symbols matching `.method` (excluding self-loops when non-self matches exist) |
| **`external`** | Outside repo index or unresolved | Stdlib, builtins, third-party libraries, deeper >1-hop re-exports, or unresolved repo calls (`dst_id = NULL`) |

### 5.3 Incremental SQLite Cache & Read-Only Fallback

`sync_repo()` stores the graph in `<root>/.pyndex.db` with three tables (`PRAGMA foreign_keys=ON`, `ON DELETE CASCADE`):
- `files(path, module, mtime_ns, size, status, imports)`
- `symbols(id, file, qualname, name, kind, sig, doc, start_line, end_line)`
- `edges(src_id, dst_name, dst_id, kind, confidence, line)`

On each invocation:
- Deleted files are removed (cascading symbol/edge cleanup).
- Only files whose `(st_mtime_ns, st_size)` changed are re-parsed.
- Whenever any file was added, modified, or deleted, `resolve_edges()` re-resolves edges across the graph.
- **Read-only / corrupt-DB fallback:** If opening or initializing `<root>/.pyndex.db` raises `sqlite3.DatabaseError` (read-only filesystem or corrupt cache file), `pyndex` automatically falls back to `<tempdir>/pyndex_<sha1(root)[:12]>.db`.

---

## 6. MCP Protocol Reference

`pyndex.py mcp <abs_dir>` speaks line-delimited JSON-RPC 2.0 over `stdin`/`stdout`. Each `tools/call` invokes `run_query()`, so the index stays fresh across agent edits between tool calls.

### 6.1 Supported Methods

| Method | Response Fields |
| :--- | :--- |
| `initialize` | `protocolVersion: "2025-11-25"`, `capabilities: {"tools": {}}`, `serverInfo: {"name": "pyndex", "version": "1.0.0"}` |
| `server/discover` | `resultType: "complete"`, `ttlMs: 0`, `cacheScope: "private"`, `supportedVersions: ["2026-07-28"]`, `capabilities: {"tools": {}}`, `_meta.io.modelcontextprotocol/serverInfo` |
| `tools/list` | `resultType: "complete"`, `ttlMs: 0`, `cacheScope: "private"`, `tools: [...]` |
| `tools/call` | `resultType: "complete"`, `content: [{"type": "text", "text": ...}]`, plus `structuredContent` on success or `isError: true` on symbol/argument error |

JSON-RPC notifications (requests without `"id"`) are ignored without replying.

### 6.2 Exposed MCP Tools

All three tools advertise `"annotations": {"readOnlyHint": true}`:

1. **`repo_map`**: `{"top": {"type": "integer", "minimum": 1}}` (optional)
2. **`repo_read`**: `{"symbol": {"type": "string"}, "neighbors": {"type": "boolean"}}` (`required: ["symbol"]`)
3. **`repo_impact`**: `{"symbol": {"type": "string"}, "depth": {"type": "integer", "minimum": 1}}` (`required: ["symbol"]`)

### 6.3 Error Handling
- Malformed JSON: `-32700` (`Parse error`)
- Non-dict `params`, unknown tool name, or non-string `symbol`: `-32602` (`Invalid params` / `Invalid tool or params`)
- Unknown JSON-RPC method: `-32601` (`Method not found: <method>`)
- Runtime/query errors inside `tools/call` (e.g., non-integer `depth`, symbol not found, ambiguous symbol): returns `{"resultType": "complete", "isError": True, ...}` without crashing the stdio server.

### 6.4 Example Client Configuration & Verification

```json
{
  "mcpServers": {
    "pyndex": {
      "command": "python3",
      "args": ["/abs/path/to/pyndex-lite/pyndex.py", "mcp", "/abs/path/to/target-repo"]
    }
  }
}
```

Verify live MCP compliance with the official MCP Inspector CLI:

```bash
npx -y @modelcontextprotocol/inspector --cli \
  python3 /abs/path/to/pyndex-lite/pyndex.py mcp /abs/path/to/pyndex-lite/tests/fixtures/sample_app \
  --method tools/list

npx -y @modelcontextprotocol/inspector --cli \
  python3 /abs/path/to/pyndex-lite/pyndex.py mcp /abs/path/to/pyndex-lite/tests/fixtures/sample_app \
  --method tools/call --tool-name repo_impact --tool-arg symbol=verify_token
```

---

## 7. Known Limitations

1. **Calls outside function/method bodies are not indexed:** Module-level script calls, class-body statements, decorators, and default-argument expressions are not recorded as call edges.
2. **Module-level `if` / `try` definitions are skipped:** `extract_file` extracts top-level and nested definitions inside `ClassDef`, `FunctionDef`, and `AsyncFunctionDef`, not definitions wrapped inside module-level `if` or `try` blocks.
3. **One-level re-exports only:** Package re-exports (`from pkg import x` where `pkg/__init__.py` imports `x`) resolve across one hop; multi-hop re-export chains fall back to `external`.
4. **Static AST boundaries:** Dynamic dispatch (`getattr`, callbacks, plugin hooks, monkey-patching, `import *`) and chained calls like `foo().bar()` cannot be resolved to exact targets; attribute calls (`obj.method()`) are fanned out as `candidate` across up to 8 matches.
5. **Module paths depend on the scanned root:** A single leading `src/` path component is stripped automatically (`src/pkg/mod.py` -> `pkg.mod`), but non-standard package roots should be scanned directly.
6. **Cache file creation:** Scanning a writable repository creates `<root>/.pyndex.db` (excluded automatically from `.py` scanning, though visible to `git status` unless `.pyndex.db` is in `.gitignore`).
