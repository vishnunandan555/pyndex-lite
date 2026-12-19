#!/usr/bin/env python3
"""pyndex: Zero-dependency Python code graph & MCP 2026-07-28 stdio server."""

import argparse, ast, hashlib, json, os, sqlite3, sys, tempfile
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"}
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY,module TEXT,mtime_ns INT,size INT,"
    "status TEXT,imports TEXT);CREATE TABLE IF NOT EXISTS symbols(id INTEGER PRIMARY KEY,"
    "file TEXT REFERENCES files(path) ON DELETE CASCADE,qualname TEXT,name TEXT,kind TEXT,sig TEXT,"
    "doc TEXT,start_line INT,end_line INT);CREATE TABLE IF NOT EXISTS edges(src_id INTEGER "
    "REFERENCES symbols(id) ON DELETE CASCADE,dst_name TEXT,dst_id INTEGER REFERENCES symbols(id)"
    " ON DELETE SET NULL,kind TEXT,confidence TEXT,line INT);"
)


def call_name(n: ast.AST) -> str:
    """Extract a dotted name from an AST call/base expression, preserving super()."""
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super" and not n.args:
        return "__super__"
    return (f"{pre}.{n.attr}" if (pre := call_name(n.value)) else n.attr) if isinstance(n, ast.Attribute) else ""


def extract_imports(tree: ast.Module, mod: str, is_init: bool) -> dict[str, str]:
    """Extract {local_alias: dotted_target} from import statements."""
    imps, parts = {}, (mod.split(".") if mod else [])
    pkg = parts if is_init else parts[:-1]  # __init__.py represents the package itself
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imps.update({a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0]
                         for a in n.names})
        elif isinstance(n, ast.ImportFrom):
            bp = pkg[: max(0, len(pkg) - (n.level - 1))] if n.level else []
            base = ".".join([*bp, *([n.module] if n.module else [])]) if n.level else (n.module or "")
            imps.update({a.asname or a.name: f"{base}.{a.name}" if base else a.name
                         for a in n.names if a.name != "*"})
    return imps


def extract_file(path: Path, mod: str, is_init: bool) -> tuple[str, list[tuple], list[tuple], dict[str, str]]:
    """Parse a Python file and return (status, symbol_tuples, raw_edges, imports)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return f"{type(exc).__name__}: {exc}", [], [], {}
    syms, edges = [], []

    def visit(stmts: list[ast.stmt], scope: list[str], in_cls: bool, owner: str | None) -> None:
        for s in stmts:
            if isinstance(s, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                is_c = isinstance(s, ast.ClassDef)
                # Skip @typing.overload type stubs so they never shadow real implementations.
                if not is_c and any((d.id if isinstance(d, ast.Name) else getattr(d, "attr", "")) == "overload"
                                    for d in s.decorator_list):
                    continue
                qual = ".".join([*scope, s.name]) if scope else s.name
                kind = "class" if is_c else (
                    ("async_" if isinstance(s, ast.AsyncFunctionDef) else "") + ("method" if in_cls else "func"))
                sig = (f"({', '.join(ast.unparse(b) for b in s.bases)})" if s.bases else "") if is_c else (
                    f"({ast.unparse(s.args)})" + (f" -> {ast.unparse(s.returns)}" if s.returns else ""))
                if is_c:
                    edges.extend((qual, bn, "inherits", s.lineno) for b in s.bases if (bn := call_name(b)))
                doc = next((ln.strip() for ln in (ast.get_docstring(s) or "").splitlines() if ln.strip()), "")
                syms.append((qual, s.name, kind, sig, doc, s.lineno, s.end_lineno or s.lineno))
                visit(s.body, [*scope, s.name], is_c, None if is_c else qual)
            elif owner:
                edges.extend((owner, t, "calls", n.lineno)
                             for n in ast.walk(s) if isinstance(n, ast.Call) and (t := call_name(n.func)))

    visit(tree.body, [mod] if mod else [], False, None)
    return "ok", syms, edges, extract_imports(tree, mod, is_init)


def resolve_edges(conn: sqlite3.Connection) -> None:
    """Resolve all edges to repo symbols and tag exact, candidate, or external."""
    # Dedupe expanded candidate rows before re-resolving on incremental sync.
    conn.execute("DELETE FROM edges WHERE confidence='candidate' AND rowid NOT IN "
                 "(SELECT MIN(rowid) FROM edges GROUP BY src_id,dst_name,kind,line)")
    by_qual, by_name, info, parents = {}, {}, {}, {}
    for r in conn.execute("SELECT id,file,qualname,name,kind FROM symbols"):
        by_qual[r["qualname"]], info[r["id"]] = r["id"], (r["file"], r["qualname"], r["kind"])
        by_name.setdefault(r["name"], []).append(r["id"])
    fmeta = {r["path"]: (r["module"], json.loads(r["imports"] or "{}"))
             for r in conn.execute("SELECT path,module,imports FROM files")}

    def res(sid: int, dst: str, kind: str) -> tuple[list[int], str]:
        sf, sq, sk = info[sid]
        mod, imps = fmeta[sf]
        if kind == "calls" and sk in ("method", "async_method") and dst.startswith(("self.", "cls.", "__super__.")):
            pre, attr = dst.split(".", 1)
            cid = by_qual.get(sq.rsplit(".", 1)[0], -1)
            q = (list(parents.get(cid, [])) if pre == "__super__" else [cid]) if "." not in attr else []
            seen = set()
            while q:
                if (pid := q.pop(0)) in info and pid not in seen:
                    seen.add(pid)
                    if (fq := f"{info[pid][1]}.{attr}") in by_qual:
                        return [by_qual[fq]], "exact"
                    q.extend(parents.get(pid, []))
            return [], "external"
        for i in range(len(parts := sq.split(".")) - 1, 0, -1):
            if (c := ".".join(parts[:i]) + "." + dst) in by_qual:
                return [by_qual[c]], "exact"
        head, *rest = dst.split(".", 1)
        if head in imps:
            full = imps[head] + (f".{rest[0]}" if rest else "")
            return ([by_qual[full]], "exact") if full in by_qual else ([], "external")
        if (same := f"{mod}.{dst}" if mod else dst) in by_qual:
            return [by_qual[same]], "exact"
        # Fan out dynamic calls across non-self matches to avoid false self-loops.
        if "." in dst and (m := by_name.get(dst.rsplit(".", 1)[-1], [])):
            return ([x for x in m if x != sid] or m)[:8], "candidate"
        return [], "external"

    upd, extra = [], []
    # Resolve inheritance first so self./cls./super() calls can walk parent classes.
    for kf, is_inh in [("kind='inherits'", True), ("kind!='inherits'", False)]:
        for r in conn.execute(f"SELECT rowid,src_id,dst_name,kind,line FROM edges WHERE {kf}"):
            dids, conf = res(r["src_id"], r["dst_name"], r["kind"])
            if is_inh and dids:
                parents.setdefault(r["src_id"], []).append(dids[0])
            upd.append((dids[0] if dids else None, conf, r["rowid"]))
            extra.extend((r["src_id"], r["dst_name"], d, r["kind"], conf, r["line"]) for d in dids[1:])
    conn.executemany("UPDATE edges SET dst_id=?,confidence=? WHERE rowid=?", upd)
    extra and conn.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)", extra)


def sync_repo(root: Path) -> sqlite3.Connection:
    """Incrementally sync the SQLite code graph with Python files on disk."""
    # Fall back to temp storage when targeting read-only directories.
    try:
        conn = sqlite3.connect(root / ".pyndex.db")
        conn.executescript(SCHEMA)
    except sqlite3.OperationalError:
        conn = sqlite3.connect(Path(tempfile.gettempdir()) /
                               f"pyndex_{hashlib.sha1(str(root).encode()).hexdigest()[:12]}.db")
        conn.executescript(SCHEMA)
    conn.row_factory, _ = sqlite3.Row, conn.execute("PRAGMA foreign_keys=ON")
    disk = {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.stat().st_size)
            for dp, dns, fns in os.walk(root) if [dns.__setitem__(slice(None), [d for d in dns if d not in SKIP_DIRS])]
            for fn in fns if fn.endswith(".py") and not (p := Path(dp) / fn).is_symlink()}
    dbf = {r["path"]: (r["mtime_ns"], r["size"]) for r in conn.execute("SELECT path,mtime_ns,size FROM files")}
    if deleted := set(dbf) - set(disk):
        conn.executemany("DELETE FROM files WHERE path=?", [(p,) for p in deleted])
    for rel in (dirty := [p for p, m in disk.items() if dbf.get(p) != m]):
        ps = list(Path(rel).with_suffix("").parts)
        mod = ".".join(ps[:-1] if ps and ps[-1] == "__init__" else ps)
        status, syms, raw_edges, imps = extract_file(root / rel, mod, Path(rel).name == "__init__.py")
        conn.execute("DELETE FROM files WHERE path=?", (rel,))
        conn.execute("INSERT INTO files VALUES(?,?,?,?,?,?)", (rel, mod, *disk[rel], status, json.dumps(imps)))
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
    if r := conn.execute("SELECT * FROM symbols WHERE qualname=?", (target,)).fetchone():
        return dict(r), None
    rows = conn.execute("SELECT * FROM symbols WHERE name=? OR qualname LIKE ? ORDER BY file,start_line",
                        (target, f"%.{target}")).fetchall()
    if len(rows) == 1:
        return dict(rows[0]), None
    if not rows and "." in target:
        cls_p, attr = target.rsplit(".", 1)
        q, seen = [r["id"] for r in conn.execute("SELECT id FROM symbols WHERE kind='class' AND "
                                                "(qualname=? OR name=?)", (cls_p, cls_p))], set()
        while q:
            if (cid := q.pop(0)) not in seen:
                seen.add(cid)
                for e in conn.execute("SELECT s.id,s.qualname FROM edges e JOIN symbols s ON s.id=e.dst_id "
                                      "WHERE e.src_id=? AND e.kind='inherits'", (cid,)):
                    if r := conn.execute("SELECT * FROM symbols WHERE qualname=?",
                                         (f"{e['qualname']}.{attr}",)).fetchone():
                        return dict(r), None
                    q.append(e["id"])
    return None, {"error": f"{'Ambiguous' if rows else 'Symbol not found'}: {target}",
                  "matches": [dict(x) for x in rows]}


def query_map(conn: sqlite3.Connection, top: int | None = None) -> dict:
    """Return an architectural skeleton grouped by file, ranked by symbol graph degree."""
    files = [dict(r) for r in conn.execute("SELECT path,module,status FROM files ORDER BY path")]
    rows = conn.execute("SELECT s.*,(SELECT COUNT(*) FROM edges e WHERE e.src_id=s.id OR e.dst_id=s.id) AS degree "
                        "FROM symbols s ORDER BY degree DESC,s.file,s.start_line").fetchall()
    by_file: dict[str, list[dict]] = {}
    [by_file.setdefault(s["file"], []).append(dict(s))
     for s in sorted((rows[:top] if top and top > 0 else rows), key=lambda x: (x["file"], x["start_line"]))]
    return {"files": files, "symbols_by_file": by_file, "total_symbols": len(rows)}


def query_read(conn: sqlite3.Connection, root: Path, symbol: str, neighbors: bool = False) -> dict:
    """Read exact source lines of a symbol, outlining oversized classes for agent context."""
    sym, err = resolve_symbol(conn, symbol)
    if err:
        return err
    src = (root / sym["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
    if sym["kind"] == "class" and sym["end_line"] - sym["start_line"] > 60:
        kids = conn.execute("SELECT start_line,end_line,kind,name,sig FROM symbols WHERE qualname LIKE ? "
                            "ORDER BY start_line", (f"{sym['qualname']}.%",)).fetchall()
        source = "\n".join([*src[sym["start_line"] - 1 : min(sym["end_line"], sym["start_line"] + 19)],
                            f"  # ... ({sym['end_line']-sym['start_line']+1} lines; read Class.method)",
                            *(f"  L{k['start_line']}-{k['end_line']} [{k['kind']}] {k['name']}{k['sig']}"
                              for k in kids)])
    else:
        source = "\n".join(src[sym["start_line"] - 1 : sym["end_line"]])
    res: dict = {"symbol": sym, "source": source}
    if neighbors:
        res["callers"] = [dict(r) for r in conn.execute(
            "SELECT s.qualname,s.file,e.line,e.kind,e.confidence FROM edges e JOIN symbols s ON s.id=e.src_id "
            "WHERE e.dst_id=? ORDER BY s.file,e.line", (sym["id"],))]
        res["callees"] = [dict(r) for r in conn.execute(
            "SELECT COALESCE(d.qualname,e.dst_name) AS target,d.file,e.line,e.kind,e.confidence FROM edges e "
            "LEFT JOIN symbols d ON d.id=e.dst_id WHERE e.src_id=? ORDER BY e.line", (sym["id"],))]
    return res


def query_impact(conn: sqlite3.Connection, symbol: str, depth: int = 3, exact_only: bool = False) -> dict:
    """Compute cycle-safe multi-hop upstream blast radius for a symbol."""
    sym, err = resolve_symbol(conn, symbol)
    if err:
        return err
    f = "AND e.confidence='exact'" if exact_only else ""
    # Track comma-delimited visited IDs so direct and mutual cycles terminate safely.
    rows = conn.execute(
        f"WITH RECURSIVE c(n,d,cf,vl,v) AS (SELECT e.src_id,1,e.confidence,e.line,','||?||','||e.src_id||',' FROM "
        f"edges e WHERE e.dst_id=? {f} UNION ALL SELECT e.src_id,c.d+1,CASE WHEN c.cf='candidate' OR e.confidence="
        f"'candidate' THEN 'candidate' ELSE 'exact' END,e.line,c.v||e.src_id||',' FROM edges e JOIN c ON e.dst_id=c.n "
        f"WHERE c.d<? {f} AND instr(c.v,','||e.src_id||',')=0) SELECT s.id,s.qualname,s.file,s.start_line,MIN(c.d) "
        f"AS depth,c.vl AS via_line,CASE WHEN MIN(CASE WHEN c.cf='exact' THEN 0 ELSE 1 END)=0 THEN 'exact' ELSE "
        f"'candidate' END AS confidence FROM c JOIN symbols s ON s.id=c.n GROUP BY s.id ORDER BY depth,s.file,"
        f"s.start_line", (sym["id"], sym["id"], depth)).fetchall()
    return {"root": sym, "depth": depth, "exact_only": exact_only, "impacted": [dict(r) for r in rows]}


def format_output(cmd: str, data: dict) -> str:
    """Format query results into compact human-readable text."""
    if "error" in data:
        return "\n".join([data["error"], *(f"  - {m['qualname']} ({m['file']}:{m['start_line']})"
                                           for m in data.get("matches", []))])
    if cmd == "map":
        out = [f"{f['path']}  [ERROR: {f['status']}]" if f["status"] != "ok" else "\n".join([
            f"{f['path']} ({len(syms)} symbols)", *(
                f"  L{s['start_line']}-{s['end_line']} [{s['kind']}] {s['name']}{s['sig']} (deg={s['degree']})"
                + (f"  # {s['doc']}" if s["doc"] else "") for s in syms)])
            for f in data["files"] if f["status"] != "ok" or (syms := data["symbols_by_file"].get(f["path"]))]
        return "\n".join(out) or "No Python symbols found."
    if cmd == "read":
        s = data["symbol"]
        out = [f"# {s['qualname']} ({s['file']}:{s['start_line']}-{s['end_line']})",
               *(f"{i:4d} | {ln}" for i, ln in enumerate(data["source"].splitlines(), s["start_line"]))]
        for lbl, key, arr, tf in [("Callers", "callers", "<-", "qualname"), ("Callees", "callees", "->", "target")]:
            if key in data:
                out += [f"{lbl} ({len(data[key])}):", *(f"  {arr} {c[tf]} ({c.get('file') or ''}:{c['line']})"
                                                       f" [{c['confidence']}]" for c in data[key])]
        return "\n".join(out)
    r = data["root"]
    return "\n".join([f"Impact for {r['qualname']} ({r['file']}:{r['start_line']}) [depth<={data['depth']}]:",
                      *([f"{'  '*i['depth']}- [{i['confidence']}] {i['qualname']} ({i['file']}:{i['via_line']})"
                         for i in data["impacted"]] or ["  (no upstream callers)"])])


def run_query(cmd: str, root: Path, opts: dict) -> tuple[dict, str]:
    """Sync repo and execute a graph query, returning (data, formatted_text)."""
    conn = sync_repo(root)
    try:
        data = (query_map(conn, opts.get("top")) if cmd == "map" else
                query_read(conn, root, opts["symbol"], bool(opts.get("neighbors"))) if cmd == "read" else
                query_impact(conn, opts["symbol"], int(opts.get("depth") or 3), bool(opts.get("exact_only"))))
        return data, format_output(cmd, data)
    finally:
        conn.close()


MCP_TOOLS = [
    {"name": f"repo_{n}", "description": d, "annotations": {"readOnlyHint": True}, "inputSchema": {
        "type": "object", "properties": p, **({"required": ["symbol"]} if req else {})}}
    for n, d, p, req in [
        ("map", "Repo skeleton.", {"top": {"type": "integer", "minimum": 1}}, False),
        ("read", "Read symbol.", {"symbol": {"type": "string"}, "neighbors": {"type": "boolean"}}, True),
        ("impact", "Blast radius.", {"symbol": {"type": "string"}, "depth": {"type": "integer", "minimum": 1},
                                     "exact_only": {"type": "boolean"}}, True),
    ]
]


def run_mcp(root: Path) -> int:
    """Run stateless MCP 2026-07-28 JSON-RPC 2.0 server over stdin/stdout."""
    def reply(rid: object, res: dict | None = None, err: tuple[int, str] | None = None) -> None:
        pl = {"error": {"code": err[0], "message": err[1]}} if err else {"result": res}
        print(json.dumps({"jsonrpc": "2.0", "id": rid, **pl}), flush=True)

    for raw in sys.stdin:
        if not (line := raw.strip()):
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            reply(None, err=(-32700, "Parse error"))
            continue
        if not isinstance(req, dict) or "id" not in req:
            continue
        rid, meth, params = req["id"], req.get("method"), req.get("params") or {}
        if not isinstance(params, dict):
            reply(rid, err=(-32602, "Invalid params"))
        elif meth in ("server/discover", "tools/list"):
            ex = ({"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}, "_meta": {
                "io.modelcontextprotocol/serverInfo": {"name": "pyndex", "version": "1.0.0"}}}
                if meth == "server/discover" else {"tools": MCP_TOOLS})
            reply(rid, {"resultType": "complete", "ttlMs": 0, "cacheScope": "private", **ex})
        elif meth == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            cmd = name[5:] if isinstance(name, str) and name.startswith("repo_") else ""
            if cmd not in {"map", "read", "impact"} or not isinstance(args, dict) or (
                    cmd in ("read", "impact") and not isinstance(args.get("symbol"), str)):
                reply(rid, err=(-32602, "Invalid tool or params"))
            else:
                data, text = run_query(cmd, root, args)
                reply(rid, {"resultType": "complete", "content": [{"type": "text", "text": text}],
                            **({"isError": True} if "error" in data else {"structuredContent": data})})
        else:
            reply(rid, err=(-32601, f"Method not found: {meth}"))


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    p = argparse.ArgumentParser(prog="pyndex")
    sub = p.add_subparsers(dest="command", required=True)
    for name, pos, opts in [
        ("map", ("dir", {"nargs": "?", "default": "."}), [("--top", {"type": int})]),
        ("read", ("symbol", {}), [("--dir", {"default": "."}), ("--neighbors", {"action": "store_true"})]),
        ("impact", ("symbol", {}), [("--dir", {"default": "."}), ("--depth", {"type": int, "default": 3}),
                                    ("--exact-only", {"action": "store_true"})]),
        ("mcp", ("dir", {"nargs": "?", "default": "."}), []),
    ]:
        sp = sub.add_parser(name)
        [sp.add_argument(f, **kw) for f, kw in [pos, *opts]]
        name != "mcp" and sp.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    if not (root := Path(args.dir).resolve()).is_dir():
        return 1
    if args.command == "mcp":
        return run_mcp(root) or 0
    data, text = run_query(args.command, root, vars(args))
    return (print(json.dumps(data, indent=2) if args.json else text) or 0) or (1 if "error" in data else 0)


if __name__ == "__main__":
    raise SystemExit(main())
