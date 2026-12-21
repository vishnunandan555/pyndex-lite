#!/usr/bin/env python3
"""pyndex: Zero-dependency Python code graph & MCP 2026-07-28 stdio server."""

from __future__ import annotations

import argparse, ast, hashlib, json, os, sqlite3, sys, tempfile
from pathlib import Path

SKIP_DIRS = {".git", ".bench", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"}
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY,module TEXT,mtime_ns INT,size INT,status TEXT,"
    "imports TEXT);CREATE TABLE IF NOT EXISTS symbols(id INTEGER PRIMARY KEY,file TEXT REFERENCES files(path)"
    " ON DELETE CASCADE,qualname TEXT,name TEXT,kind TEXT,sig TEXT,doc TEXT,start_line INT,end_line INT);"
    "CREATE TABLE IF NOT EXISTS edges(src_id INT REFERENCES symbols(id) ON DELETE CASCADE,dst_name TEXT,"
    "dst_id INT REFERENCES symbols(id) ON DELETE SET NULL,kind TEXT,confidence TEXT,line INT);"
)


def call_name(node: ast.AST) -> str:
    """Extract a dotted name from an AST call/base expression, preserving super()."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "super" and not node.args:
        return "__super__"
    return (f"{pre}.{node.attr}" if (pre := call_name(node.value)) else "") if isinstance(node, ast.Attribute) else ""


def extract_imports(tree: ast.Module, module: str, is_init: bool) -> dict[str, str]:
    """Extract {local_alias: dotted_target} from import statements."""
    imports: dict[str, str] = {}
    pkg = (module.split(".") if module else [])[: None if is_init else -1]  # __init__ is package root
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update({a.asname or (t := a.name.split(".", 1)[0]): a.name if a.asname else t for a in node.names})
        elif isinstance(node, ast.ImportFrom):
            bp = pkg[: max(0, len(pkg) - (node.level - 1))] if node.level else []
            base = ".".join([*bp, *([node.module] if node.module else [])]) if node.level else (node.module or "")
            imports.update({a.asname or a.name: f"{base}.{a.name}" if base else a.name
                            for a in node.names if a.name != "*"})
    return imports


def extract_file(path: Path, module: str, is_init: bool) -> tuple[str, list[tuple], list[tuple], dict[str, str]]:
    """Parse a Python file and return (status, symbol_tuples, raw_edges, imports)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return f"{type(exc).__name__}: {exc}", [], [], {}
    symbols, edges = [], []

    def visit(stmts: list[ast.stmt], scope: list[str], in_class: bool, owner: str | None) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                is_cls = isinstance(stmt, ast.ClassDef)
                qual = ".".join([*scope, stmt.name]) if scope else stmt.name
                kind = "class" if is_cls else (
                    ("async_" if isinstance(stmt, ast.AsyncFunctionDef) else "") + ("method" if in_class else "func"))
                if is_cls:
                    edges.extend((qual, bn, "inherits", stmt.lineno) for b in stmt.bases if (bn := call_name(b)))
                sig = (f"({', '.join(ast.unparse(b) for b in stmt.bases)})" if stmt.bases else "") if is_cls else (
                    f"({ast.unparse(stmt.args)})" + (f" -> {ast.unparse(stmt.returns)}" if stmt.returns else ""))
                symbols.append((qual, stmt.name, kind, sig, "", stmt.lineno, stmt.end_lineno or stmt.lineno))
                visit(stmt.body, [*scope, stmt.name], is_cls, None if is_cls else qual)
            elif owner:
                # Only calls inside def/async def bodies have an owning symbol for call-graph edges.
                edges.extend((owner, tgt, "calls", n.lineno)
                             for n in ast.walk(stmt) if isinstance(n, ast.Call) and (tgt := call_name(n.func)))

    visit(tree.body, [module] if module else [], False, None)
    return "ok", symbols, edges, extract_imports(tree, module, is_init)


def resolve_edges(conn: sqlite3.Connection) -> None:
    """Resolve all edges to repo symbols and tag exact, candidate, or external."""
    # Dedupe expanded candidate rows before re-resolving on incremental sync.
    conn.execute("DELETE FROM edges WHERE confidence='candidate' AND rowid NOT IN "
                 "(SELECT MIN(rowid) FROM edges GROUP BY src_id,dst_name,kind,line)")
    by_qual, by_name, info, parents = {}, {}, {}, {}
    for row in conn.execute("SELECT id,file,qualname,name,kind FROM symbols"):
        by_qual[row["qualname"]], info[row["id"]] = row["id"], (row["file"], row["qualname"], row["kind"])
        by_name.setdefault(row["name"], []).append(row["id"])
    file_meta = {r["path"]: (r["module"], json.loads(r["imports"] or "{}"))
                 for r in conn.execute("SELECT path,module,imports FROM files")}
    mod_imports = {m: imps for m, imps in file_meta.values()}

    def resolve_one(src_id: int, dst: str, kind: str) -> tuple[list[int], str]:
        src_file, src_qual, src_kind = info[src_id]
        mod, imports = file_meta[src_file]
        if kind == "calls" and "method" in src_kind and dst.startswith(("self.", "cls.", "__super__.")):
            # Restrict BFS to direct unchained attributes on self/cls/super() for high-precision edges.
            prefix, attr = dst.split(".", 1)
            cls_id = by_qual.get(src_qual.rsplit(".", 1)[0], -1)
            queue = (list(parents.get(cls_id, [])) if prefix == "__super__" else [cls_id]) if "." not in attr else []
            seen: set[int] = set()
            while queue:
                if (pid := queue.pop(0)) in info and pid not in seen:
                    seen.add(pid)
                    if (parent_meth := f"{info[pid][1]}.{attr}") in by_qual:
                        return [by_qual[parent_meth]], "exact"
                    queue.extend(parents.get(pid, []))
            return [], "external"
        # Check enclosing scopes (innermost first) before file-level imports to respect shadowing.
        for i in range(len(parts := src_qual.split(".")), 0, -1):
            if (cand := ".".join(parts[:i]) + "." + dst) in by_qual:
                return [by_qual[cand]], "exact"
        head, *rest = dst.split(".", 1)
        if head in imports:
            full = imports[head] + (f".{rest[0]}" if rest else "")
            # Follow one hop of barrel re-exports (e.g. pkg/__init__.py -> submodule) if missing locally.
            if full not in by_qual and "." in full and (m := full.rsplit(".", 1))[0] in mod_imports:
                full = mod_imports[m[0]].get(m[1], full)
            return ([by_qual[full]], "exact") if full in by_qual else ([], "external")
        if (same_mod := f"{mod}.{dst}" if mod else dst) in by_qual:
            return [by_qual[same_mod]], "exact"
        # Fan out dynamic calls across non-self matches (capped) to avoid false self-loops.
        if "." in dst and (matches := by_name.get(dst.rsplit(".", 1)[-1], [])):
            return ([m for m in matches if m != src_id] or matches)[:8], "candidate"
        return [], "external"

    updates, extra_rows = [], []
    # Resolve inheritance first so self./cls./super() calls can walk parent classes.
    for where_sql, is_inh in [("kind='inherits'", True), ("kind!='inherits'", False)]:
        for row in conn.execute(f"SELECT rowid,src_id,dst_name,kind,line FROM edges WHERE {where_sql}"):
            dids, conf = resolve_one(row["src_id"], row["dst_name"], row["kind"])
            if is_inh and dids:
                parents.setdefault(row["src_id"], []).append(dids[0])
            updates.append((dids[0] if dids else None, conf, row["rowid"]))
            extra_rows.extend((row["src_id"], row["dst_name"], d, row["kind"], conf, row["line"]) for d in dids[1:])
    conn.executemany("UPDATE edges SET dst_id=?,confidence=? WHERE rowid=?", updates)
    if extra_rows:
        conn.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)", extra_rows)


def sync_repo(root: Path) -> sqlite3.Connection:
    """Incrementally sync the SQLite code graph with Python files on disk."""
    # Fall back to temp storage when targeting read-only directories.
    conn = None
    try:
        conn = sqlite3.connect(root / ".pyndex.db")
        conn.executescript(SCHEMA)
    except sqlite3.DatabaseError:
        conn and conn.close()
        conn = sqlite3.connect(Path(tempfile.gettempdir()) /
                               f"pyndex_{hashlib.sha1(str(root).encode()).hexdigest()[:12]}.db")
        conn.executescript(SCHEMA)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")

    disk: dict[str, tuple[int, int]] = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS)
        for fn in sorted(fns):
            # Skip symlinks to prevent directory loops and accidental indexing outside the repo root.
            if fn.endswith(".py") and not (full := Path(dp) / fn).is_symlink():
                disk[full.relative_to(root).as_posix()] = (full.stat().st_mtime_ns, full.stat().st_size)

    db_files = {r["path"]: (r["mtime_ns"], r["size"]) for r in conn.execute("SELECT path,mtime_ns,size FROM files")}
    if deleted := set(db_files) - set(disk):
        conn.executemany("DELETE FROM files WHERE path=?", [(p,) for p in deleted])
    for rel in (dirty := [p for p, meta in disk.items() if db_files.get(p) != meta]):
        # Strip a single leading src/ folder so src-layout packages match standard import paths.
        p = p[1:] if len(p := Path(rel).with_suffix("").parts) > 1 and p[0] == "src" else p
        mod = ".".join(p[:-1] if p and p[-1] == "__init__" else p)
        status, syms, raw_edges, imports = extract_file(root / rel, mod, Path(rel).name == "__init__.py")
        conn.execute("DELETE FROM files WHERE path=?", (rel,))
        conn.execute("INSERT INTO files VALUES(?,?,?,?,?,?)", (rel, mod, *disk[rel], status, json.dumps(imports)))
        q2id = {s[0]: conn.execute("INSERT INTO symbols(file,qualname,name,kind,sig,doc,start_line,end_line) "
                                   "VALUES(?,?,?,?,?,?,?,?)", (rel, *s)).lastrowid for s in syms}
        conn.executemany("INSERT INTO edges VALUES(?,?,NULL,?,'external',?)",
                         [(q2id[sq], dn, k, ln) for sq, dn, k, ln in raw_edges if sq in q2id])
    if deleted or dirty:
        resolve_edges(conn)
    conn.commit()
    return conn


def resolve_symbol(conn: sqlite3.Connection, target: str) -> tuple[dict | None, dict | None]:
    """Resolve a symbol by qualname, short name, or inherited Class.method."""
    if row := conn.execute("SELECT * FROM symbols WHERE qualname=?", (target,)).fetchone():
        return dict(row), None
    rows = conn.execute("SELECT * FROM symbols WHERE name=? OR substr(qualname,-length(?))=? ORDER BY file,start_line",
                        (target, f".{target}", f".{target}")).fetchall()
    if len(rows) == 1:
        return dict(rows[0]), None
    if not rows and "." in target:
        cls_part, attr = target.rsplit(".", 1)
        # Walk inherited parent classes via UNION (automatically cycle-safe).
        if inherited := conn.execute(
            "WITH RECURSIVE p(id) AS (SELECT id FROM symbols WHERE kind='class' AND (qualname=? OR name=?) UNION "
            "SELECT e.dst_id FROM edges e JOIN p ON e.src_id=p.id WHERE e.kind='inherits' AND e.dst_id IS NOT NULL) "
            "SELECT s.* FROM p JOIN symbols c ON c.id=p.id JOIN symbols s ON s.qualname=c.qualname||'.'||? LIMIT 1",
            (cls_part, cls_part, attr)).fetchone():
            return dict(inherited), None
    return None, {"error": f"{'Ambiguous' if rows else 'Symbol not found'}: {target}",
                  "matches": [dict(r) for r in rows]}


def query_map(conn: sqlite3.Connection, top: int | None = None) -> dict:
    """Return an architectural skeleton grouped by file, ranked by symbol graph degree."""
    files = [dict(r) for r in conn.execute("SELECT path,module,status FROM files ORDER BY path")]
    rows = conn.execute("SELECT s.*,(SELECT COUNT(*) FROM edges e WHERE e.src_id=s.id OR e.dst_id=s.id) AS degree "
                        "FROM symbols s ORDER BY degree DESC,s.file,s.start_line").fetchall()
    by_file: dict[str, list[dict]] = {}
    for sym in sorted((rows[:top] if top and top > 0 else rows), key=lambda s: (s["file"], s["start_line"])):
        by_file.setdefault(sym["file"], []).append(dict(sym))
    return {"files": files, "symbols_by_file": by_file, "total_symbols": len(rows)}


def query_read(conn: sqlite3.Connection, root: Path, symbol: str, neighbors: bool = False) -> dict:
    """Read exact source lines of a symbol."""
    sym, err = resolve_symbol(conn, symbol)
    if err:
        return err
    lines = (root / sym["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
    source = "\n".join(lines[sym["start_line"] - 1 : sym["end_line"]])
    res: dict = {"symbol": sym, "source": source}
    if neighbors:
        res["callers"] = [dict(r) for r in conn.execute("SELECT s.qualname,s.file,e.line,e.kind,e.confidence FROM "
                          "edges e JOIN symbols s ON s.id=e.src_id WHERE e.dst_id=? ORDER BY s.file,e.line",
                          (sym["id"],))]
        res["callees"] = [dict(r) for r in conn.execute("SELECT COALESCE(d.qualname,e.dst_name) AS target,d.file,"
                          "e.line,e.kind,e.confidence FROM edges e LEFT JOIN symbols d ON d.id=e.dst_id WHERE "
                          "e.src_id=? ORDER BY e.line", (sym["id"],))]
    return res


def query_impact(conn: sqlite3.Connection, symbol: str, depth: int = 3) -> dict:
    """Compute cycle-safe multi-hop upstream blast radius for a symbol."""
    sym, err = resolve_symbol(conn, symbol)
    if err:
        return err
    # Track comma-delimited visited IDs so direct and mutual cycles terminate safely.
    rows = conn.execute(
        f"WITH RECURSIVE c(n,d,cf,vl,v) AS (SELECT e.src_id,1,e.confidence,e.line,','||?||','||e.src_id||',' FROM "
        f"edges e WHERE e.dst_id=? AND ?>0 UNION ALL SELECT e.src_id,c.d+1,CASE WHEN c.cf='candidate' OR "
        f"e.confidence='candidate' THEN 'candidate' ELSE 'exact' END,e.line,c.v||e.src_id||',' FROM edges e JOIN c ON "
        f"e.dst_id=c.n WHERE c.d<? AND instr(c.v,','||e.src_id||',')=0) SELECT s.id,s.qualname,s.file,"
        f"s.start_line,MIN(c.d) AS depth,c.vl AS via_line,CASE WHEN MIN(CASE WHEN c.cf='exact' THEN 0 ELSE 1 END)=0 "
        f"THEN 'exact' ELSE 'candidate' END AS confidence FROM c JOIN symbols s ON s.id=c.n GROUP BY s.id ORDER BY "
        f"depth,s.file,s.start_line", (sym["id"], sym["id"], depth, depth)).fetchall()
    return {"root": sym, "depth": depth, "impacted": [dict(r) for r in rows]}


def format_output(cmd: str, data: dict) -> str:
    """Format query results into compact human-readable text."""
    if "error" in data:
        return "\n".join([data["error"], *(f"  - {m['qualname']} ({m['file']}:{m['start_line']})"
                                           for m in data.get("matches", []))])
    if cmd == "map":
        lines = [f"{f['path']}  [ERROR: {f['status']}]" if f["status"] != "ok" else "\n".join([
            f"{f['path']} ({len(syms)} symbols)", *(
                f"  L{s['start_line']}-{s['end_line']} [{s['kind']}] {s['name']}{s['sig']} (deg={s['degree']})"
                for s in syms)])
            for f in data["files"] if f["status"] != "ok" or (syms := data["symbols_by_file"].get(f["path"]))]
        return "\n".join(lines) or "No Python symbols found."
    if cmd == "read":
        sym = data["symbol"]
        out = [f"# {sym['qualname']} ({sym['file']}:{sym['start_line']}-{sym['end_line']})",
               *(f"{i:4d} | {ln}" for i, ln in enumerate(data["source"].splitlines(), sym["start_line"]))]
        for lbl, key, arr, fld in [("Callers", "callers", "<-", "qualname"), ("Callees", "callees", "->", "target")]:
            if key in data:
                out.extend([f"{lbl} ({len(data[key])}):", *(
                    f"  {arr} {c[fld]} ({c.get('file') or ''}:{c['line']}) [{c['confidence']}]" for c in data[key])])
        return "\n".join(out)
    root = data["root"]
    return "\n".join([f"Impact for {root['qualname']} ({root['file']}:{root['start_line']}) [depth<={data['depth']}]:",
                      *([f"{'  '*i['depth']}- [{i['confidence']}] {i['qualname']} ({i['file']}:{i['via_line']})"
                         for i in data["impacted"]] or ["  (no upstream callers)"])])


def run_query(cmd: str, root: Path, opts: dict) -> tuple[dict, str]:
    """Sync repo and execute a graph query, returning (data, formatted_text)."""
    conn = sync_repo(root)
    try:
        data = (query_map(conn, opts.get("top")) if cmd == "map" else
                query_read(conn, root, opts["symbol"], bool(opts.get("neighbors"))) if cmd == "read" else
                query_impact(conn, opts["symbol"], 3 if opts.get("depth") is None else int(opts["depth"])))
        return data, format_output(cmd, data)
    finally:
        conn.close()


MCP_TOOLS = [
    {"name": f"repo_{n}", "description": d, "annotations": {"readOnlyHint": True}, "inputSchema": {
        "type": "object", "properties": p, **({"required": ["symbol"]} if req else {})}}
    for n, d, p, req in [
        ("map", "Repo skeleton.", {"top": {"type": "integer", "minimum": 1}}, False),
        ("read", "Read symbol.", {"symbol": {"type": "string"}, "neighbors": {"type": "boolean"}}, True),
        ("impact", "Blast radius.", {"symbol": {"type": "string"}, "depth": {"type": "integer", "minimum": 1}}, True)]]


def run_mcp(root: Path) -> int:
    """Run stateless MCP 2026-07-28 JSON-RPC 2.0 server over stdin/stdout."""
    def reply(rid: object, result: dict | None = None, err: tuple[int, str] | None = None) -> None:
        body = {"error": {"code": err[0], "message": err[1]}} if err else {"result": result}
        print(json.dumps({"jsonrpc": "2.0", "id": rid, **body}), flush=True)

    for raw in sys.stdin:
        if not (line := raw.strip()):
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            reply(None, err=(-32700, "Parse error"))
            continue
        # Ignore JSON-RPC notifications (no "id") per protocol rules.
        if not isinstance(req, dict) or "id" not in req:
            continue
        rid, method, params = req["id"], req.get("method"), {} if req.get("params") is None else req["params"]
        if not isinstance(params, dict):
            reply(rid, err=(-32602, "Invalid params"))
        elif method == "initialize":
            reply(rid, {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}},
                        "serverInfo": {"name": "pyndex", "version": "1.0.0"}})
        elif method in ("server/discover", "tools/list"):
            ex = ({"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}, "_meta": {
                "io.modelcontextprotocol/serverInfo": {"name": "pyndex", "version": "1.0.0"}}}
                if method == "server/discover" else {"tools": MCP_TOOLS})
            reply(rid, {"resultType": "complete", "ttlMs": 0, "cacheScope": "private", **ex})
        elif method == "tools/call":
            name, args = params.get("name"), {} if params.get("arguments") is None else params["arguments"]
            cmd = name[5:] if isinstance(name, str) and name.startswith("repo_") else ""
            if cmd not in {"map", "read", "impact"} or not isinstance(args, dict) or (
                    cmd in ("read", "impact") and not isinstance(args.get("symbol"), str)):
                reply(rid, err=(-32602, "Invalid tool or params"))
            else:
                try:
                    data, text = run_query(cmd, root, args)
                    reply(rid, {"resultType": "complete", "content": [{"type": "text", "text": text}],
                                **({"isError": True} if "error" in data else {"structuredContent": data})})
                except Exception as exc:
                    # Surface query/argument errors via MCP isError instead of crashing the stdio server.
                    reply(rid, {"resultType": "complete", "isError": True,
                                "content": [{"type": "text", "text": str(exc)}]})
        else:
            reply(rid, err=(-32601, f"Method not found: {method}"))
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(prog="pyndex")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, pos, opts in [
        ("map", ("dir", {"nargs": "?", "default": "."}), [("--top", {"type": int})]),
        ("read", ("symbol", {}), [("--neighbors", {"action": "store_true"}), ("--dir", {"default": "."})]),
        ("impact", ("symbol", {}), [("--depth", {"type": int, "default": 3}), ("--dir", {"default": "."})]),
        ("mcp", ("dir", {"nargs": "?", "default": "."}), []),
    ]:
        sp = sub.add_parser(name)
        for flag, kw in [pos, *opts]:
            sp.add_argument(flag, **kw)
        if name != "mcp":
            sp.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not (root := Path(args.dir).resolve()).is_dir():
        parser.error(f"not a directory: {args.dir}")
    if args.command == "mcp":
        return run_mcp(root)
    data, text = run_query(args.command, root, vars(args))
    print(json.dumps(data, indent=2) if args.json else text)
    return 1 if "error" in data else 0


if __name__ == "__main__":
    raise SystemExit(main())
