#!/usr/bin/env python3
"""pyndex: Zero-dependency Python code graph & MCP stdio server."""

import argparse
import ast
import json
import os
import sqlite3
import sys
from pathlib import Path

DB_NAME = ".pyndex.db"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS symbols (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL REFERENCES files(path) ON DELETE CASCADE,
    qualname TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    sig TEXT NOT NULL,
    doc TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS edges (
    src_id INTEGER NOT NULL REFERENCES symbols(id) ON DELETE CASCADE,
    dst_name TEXT NOT NULL,
    dst_id INTEGER REFERENCES symbols(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    confidence TEXT NOT NULL,
    line INTEGER NOT NULL
);
"""


def open_db(root: Path) -> sqlite3.Connection:
    """Open or initialize the SQLite graph database in the target repo root."""
    conn = sqlite3.connect(root / DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_SQL)
    return conn


def module_name(rel_path: str) -> str:
    """Convert a relative POSIX path to a dotted Python module name."""
    parts = list(Path(rel_path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def first_doc_line(node: ast.AST) -> str:
    """Return the first non-empty line of a node's docstring, or ''."""
    doc = ast.get_docstring(node) or ""
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def format_sig(node: ast.AST) -> str:
    """Build a compact signature string for a class or function AST node."""
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"({bases})" if bases else ""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        sig = f"({ast.unparse(node.args)})"
        if node.returns is not None:
            sig += f" -> {ast.unparse(node.returns)}"
        return sig
    return ""


def call_target_name(node: ast.AST) -> str:
    """Extract a dotted name from an ast.Call.func expression, or '' if dynamic."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = call_target_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def collect_calls(body: list[ast.stmt]) -> list[tuple[str, int]]:
    """Collect (target_name, lineno) for calls directly inside body, skipping nested defs."""
    calls: list[tuple[str, int]] = []
    stack: list[ast.AST] = list(reversed(body))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(node, ast.Call):
            target = call_target_name(node.func)
            if target:
                calls.append((target, node.lineno))
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return calls


def extract_file(path: Path, module: str) -> tuple[str, list[dict], list[tuple[str, str, str, int]]]:
    """Parse a Python file and return (status, symbols, raw_edges).

    Each raw edge is (src_qualname, dst_name, kind, line).
    """
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return f"{type(exc).__name__}: {exc}", [], []

    symbols: list[dict] = []
    raw_edges: list[tuple[str, str, str, int]] = []

    def visit_block(stmts: list[ast.stmt], scope: list[str], in_class: bool) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                qual = ".".join([*scope, stmt.name]) if scope else stmt.name
                symbols.append({
                    "qualname": qual,
                    "name": stmt.name,
                    "kind": "class",
                    "sig": format_sig(stmt),
                    "doc": first_doc_line(stmt),
                    "start_line": stmt.lineno,
                    "end_line": stmt.end_lineno or stmt.lineno,
                })
                for base in stmt.bases:
                    base_name = call_target_name(base)
                    if base_name:
                        raw_edges.append((qual, base_name, "inherits", stmt.lineno))
                visit_block(stmt.body, [*scope, stmt.name], True)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = ".".join([*scope, stmt.name]) if scope else stmt.name
                is_async = isinstance(stmt, ast.AsyncFunctionDef)
                if in_class:
                    kind = "async_method" if is_async else "method"
                else:
                    kind = "async_func" if is_async else "func"
                symbols.append({
                    "qualname": qual,
                    "name": stmt.name,
                    "kind": kind,
                    "sig": format_sig(stmt),
                    "doc": first_doc_line(stmt),
                    "start_line": stmt.lineno,
                    "end_line": stmt.end_lineno or stmt.lineno,
                })
                for target, lineno in collect_calls(stmt.body):
                    raw_edges.append((qual, target, "calls", lineno))
                visit_block(stmt.body, [*scope, stmt.name], False)

    prefix = [module] if module else []
    visit_block(tree.body, prefix, False)
    return "ok", symbols, raw_edges


def walk_python_files(root: Path) -> dict[str, tuple[int, int]]:
    """Walk root and return {rel_posix_path: (mtime_ns, size)} for all .py files."""
    found: dict[str, tuple[int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            full = Path(dirpath) / fname
            try:
                st = full.stat()
            except OSError:
                continue
            rel = full.relative_to(root).as_posix()
            found[rel] = (st.st_mtime_ns, st.st_size)
    return found


def sync_repo(root: Path) -> sqlite3.Connection:
    """Incrementally sync the SQLite code graph with Python files on disk."""
    conn = open_db(root)
    disk_files = walk_python_files(root)
    db_files = {
        row["path"]: (row["mtime_ns"], row["size"])
        for row in conn.execute("SELECT path, mtime_ns, size FROM files")
    }

    deleted = set(db_files) - set(disk_files)
    if deleted:
        conn.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in deleted])

    dirty = [p for p, meta in disk_files.items() if db_files.get(p) != meta]
    for rel in dirty:
        mtime_ns, size = disk_files[rel]
        mod = module_name(rel)
        status, symbols, raw_edges = extract_file(root / rel, mod)

        conn.execute("DELETE FROM files WHERE path = ?", (rel,))
        conn.execute(
            "INSERT INTO files(path, module, mtime_ns, size, status) VALUES (?, ?, ?, ?, ?)",
            (rel, mod, mtime_ns, size, status),
        )
        qual_to_id: dict[str, int] = {}
        for sym in symbols:
            cur = conn.execute(
                "INSERT INTO symbols(file, qualname, name, kind, sig, doc, start_line, end_line) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    rel,
                    sym["qualname"],
                    sym["name"],
                    sym["kind"],
                    sym["sig"],
                    sym["doc"],
                    sym["start_line"],
                    sym["end_line"],
                ),
            )
            qual_to_id[sym["qualname"]] = cur.lastrowid

        for src_qual, dst_name, kind, lineno in raw_edges:
            src_id = qual_to_id.get(src_qual)
            if src_id is not None:
                conn.execute(
                    "INSERT INTO edges(src_id, dst_name, dst_id, kind, confidence, line) "
                    "VALUES (?, ?, NULL, ?, 'unresolved', ?)",
                    (src_id, dst_name, kind, lineno),
                )

    conn.commit()
    return conn


def query_map(conn: sqlite3.Connection, top: int | None = None) -> dict:
    """Return an architectural skeleton grouped by file, ranked by symbol graph degree."""
    files = [dict(r) for r in conn.execute("SELECT path, module, status FROM files ORDER BY path")]
    rows = conn.execute(
        """
        SELECT s.id, s.file, s.qualname, s.name, s.kind, s.sig, s.doc, s.start_line, s.end_line,
               (SELECT COUNT(*) FROM edges e WHERE e.src_id = s.id OR e.dst_id = s.id) AS degree
        FROM symbols s
        ORDER BY degree DESC, s.file, s.start_line
        """
    ).fetchall()
    selected = [dict(r) for r in (rows[:top] if top is not None and top > 0 else rows)]
    by_file: dict[str, list[dict]] = {}
    for sym in selected:
        by_file.setdefault(sym["file"], []).append(sym)
    for syms in by_file.values():
        syms.sort(key=lambda s: s["start_line"])
    return {"files": files, "symbols_by_file": by_file, "total_symbols": len(rows)}


def format_map(data: dict) -> str:
    """Render the repository map as a compact human-readable skeleton."""
    lines: list[str] = []
    by_file = data["symbols_by_file"]
    for f in data["files"]:
        path = f["path"]
        syms = by_file.get(path, [])
        if f["status"] != "ok":
            lines.append(f"{path}  [ERROR: {f['status']}]")
            continue
        if not syms:
            continue
        lines.append(f"{path} ({len(syms)} symbols)")
        for s in syms:
            doc = f"  # {s['doc']}" if s["doc"] else ""
            lines.append(
                f"  L{s['start_line']}-{s['end_line']} [{s['kind']}] {s['name']}{s['sig']}"
                f" (deg={s['degree']}){doc}"
            )
    if not lines:
        return "No Python symbols found."
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(prog="pyndex", description="Python code graph & MCP server")
    sub = parser.add_subparsers(dest="command", required=True)

    p_map = sub.add_parser("map", help="Show architectural skeleton ranked by graph degree")
    p_map.add_argument("dir", nargs="?", default=".", help="Target repository directory")
    p_map.add_argument("--top", type=int, default=None, help="Limit to top N symbols by degree")
    p_map.add_argument("--json", action="store_true", help="Output JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.dir).resolve()
    if not root.is_dir():
        print(f"Error: not a directory: {root}", file=sys.stderr)
        return 1

    conn = sync_repo(root)
    try:
        if args.command == "map":
            data = query_map(conn, top=args.top)
            if args.json:
                print(json.dumps(data, indent=2))
            else:
                print(format_map(data))
            return 0
    finally:
        conn.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
