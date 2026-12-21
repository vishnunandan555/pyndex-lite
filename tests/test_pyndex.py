"""Unit and hostile-input tests for pyndex (0 Sprint lines)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import pyndex


def run_cli(*args: str) -> tuple[int, str]:
    """Run pyndex.main with captured stdout and return (exit_code, output)."""
    buf = StringIO()
    with redirect_stdout(buf):
        code = pyndex.main(list(args))
    return code, buf.getvalue()


class TestPyndexMapAndSync(unittest.TestCase):
    """Tests for lazy auto-sync, AST extraction, and the `map` command."""

    def test_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["files"], [])
            self.assertEqual(data["total_symbols"], 0)

    def test_syntax_error_does_not_crash_valid_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "good.py").write_text(
                'def greet(name: str) -> str:\n    """Say hi."""\n    return f"hi {name}"\n',
                encoding="utf-8",
            )
            (root / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")

            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)

            statuses = {f["path"]: f["status"] for f in data["files"]}
            self.assertEqual(statuses["good.py"], "ok")
            self.assertIn("SyntaxError", statuses["broken.py"])
            self.assertEqual(len(data["symbols_by_file"]["good.py"]), 1)
            self.assertEqual(data["symbols_by_file"]["good.py"][0]["name"], "greet")

    def test_lazy_sync_add_edit_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "a.py"
            f1.write_text("def alpha():\n    return 1\n", encoding="utf-8")

            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["total_symbols"], 1)

            # Edit existing file + add new file
            f1.write_text("def alpha():\n    return 1\n\ndef beta():\n    return alpha()\n", encoding="utf-8")
            f2 = root / "b.py"
            f2.write_text("class Worker:\n    async def run(self):\n        pass\n", encoding="utf-8")

            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["total_symbols"], 4)

            # Delete a.py and verify cascade cleanup
            f1.unlink()
            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual([f["path"] for f in data["files"]], ["b.py"])
            self.assertEqual(data["total_symbols"], 2)

    def test_top_limit_and_human_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                "def leaf():\n    pass\n\ndef hub():\n    leaf()\n    leaf()\n    print('ok')\n",
                encoding="utf-8",
            )
            code, out = run_cli("map", tmp, "--top", "1")
            self.assertEqual(code, 0)
            self.assertIn("hub()", out)
            self.assertNotIn("leaf()", out)


class TestEdgeResolver(unittest.TestCase):
    """Tests for cross-file edge resolution and confidence tagging."""

    def _edges_for(self, root: Path, src_qual: str) -> list[tuple[str, str | None, str, str]]:
        conn = pyndex.sync_repo(root)
        try:
            rows = conn.execute(
                """
                SELECT e.dst_name, d.qualname AS dst_qual, e.kind, e.confidence
                FROM edges e
                JOIN symbols s ON s.id = e.src_id
                LEFT JOIN symbols d ON d.id = e.dst_id
                WHERE s.qualname = ?
                ORDER BY e.line
                """,
                (src_qual,),
            ).fetchall()
            return [(r["dst_name"], r["dst_qual"], r["kind"], r["confidence"]) for r in rows]
        finally:
            conn.close()

    def test_exact_import_alias_relative_and_inheritance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            sub = pkg / "sub"
            sub.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (sub / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "helpers.py").write_text(
                "def compute(x):\n    return x + 1\n\nclass Base:\n    def save(self):\n        pass\n",
                encoding="utf-8",
            )
            (sub / "service.py").write_text(
                "import json\n"
                "from ..helpers import compute as calc, Base\n\n"
                "class Child(Base):\n"
                "    def run(self, obj):\n"
                "        calc(1)\n"
                "        self.save()\n"
                "        obj.save()\n"
                "        json.loads('{}')\n",
                encoding="utf-8",
            )

            self.assertEqual(
                self._edges_for(root, "pkg.sub.service.Child"),
                [("Base", "pkg.helpers.Base", "inherits", "exact")],
            )
            self.assertEqual(
                self._edges_for(root, "pkg.sub.service.Child.run"),
                [
                    ("calc", "pkg.helpers.compute", "calls", "exact"),
                    ("self.save", "pkg.helpers.Base.save", "calls", "exact"),
                    ("obj.save", "pkg.helpers.Base.save", "calls", "candidate"),
                    ("json.loads", None, "calls", "external"),
                ],
            )

    def test_re_resolves_when_target_file_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b = root / "b.py"
            b.write_text("def target():\n    return 1\n", encoding="utf-8")
            (root / "a.py").write_text("from b import target\n\ndef caller():\n    return target()\n", encoding="utf-8")

            self.assertEqual(
                self._edges_for(root, "a.caller"),
                [("target", "b.target", "calls", "exact")],
            )

            # Edit only b.py; a.py is untouched on disk
            b.write_text("def other():\n    pass\n\ndef target():\n    return 2\n", encoding="utf-8")
            self.assertEqual(
                self._edges_for(root, "a.caller"),
                [("target", "b.target", "calls", "exact")],
            )


class TestReadImpactDiffAndHostile(unittest.TestCase):
    """Tests for read, impact, diff-impact, and hostile filesystem/syntax inputs."""

    def test_read_slice_neighbors_and_ambiguity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mod.py").write_text(
                "def leaf():\n    return 42\n\n"
                "def caller():\n    return leaf()\n\n"
                "class A:\n    def dup(self):\n        pass\n\n"
                "class B:\n    def dup(self):\n        pass\n",
                encoding="utf-8",
            )
            code, out = run_cli("read", "leaf", "--dir", tmp, "--neighbors", "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["source"], "def leaf():\n    return 42")
            self.assertEqual([c["qualname"] for c in data["callers"]], ["mod.caller"])

            # Ambiguous symbol returns non-zero with candidate list
            code, out = run_cli("read", "dup", "--dir", tmp, "--json")
            self.assertEqual(code, 1)
            err = json.loads(out)
            self.assertEqual(len(err["matches"]), 2)

            # Unknown symbol returns non-zero
            code, _ = run_cli("read", "nonexistent", "--dir", tmp)
            self.assertEqual(code, 1)

    def test_impact_cycles_and_depth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cycles.py").write_text(
                "def a():\n    return a() + c()\n\n"
                "def b():\n    return a()\n\n"
                "def c():\n    return b()\n\n"
                "def dyn(obj):\n    return obj.a()\n",
                encoding="utf-8",
            )
            code, out = run_cli("impact", "cycles.a", "--dir", tmp, "--depth", "5", "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            impacted = {item["qualname"]: item["confidence"] for item in data["impacted"]}
            self.assertEqual(impacted["cycles.b"], "exact")
            self.assertEqual(impacted["cycles.c"], "exact")
            self.assertEqual(impacted["cycles.dyn"], "candidate")

    def test_candidate_fanout_avoids_self_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sess.py").write_text("class Session:\n    def request(self):\n        return 1\n", encoding="utf-8")
            (root / "api.py").write_text("def request(sess):\n    return sess.request()\n", encoding="utf-8")

            code, out = run_cli("impact", "Session.request", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            impacted = {i["qualname"]: i["confidence"] for i in json.loads(out)["impacted"]}
            self.assertEqual(impacted.get("api.request"), "candidate")

    def test_read_inherited_class_method(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mixins.py").write_text(
                "class BaseMixin:\n    def handle(self):\n        return 'ok'\n\n"
                "class Child(BaseMixin):\n    pass\n",
                encoding="utf-8",
            )
            code, out = run_cli("read", "Child.handle", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            self.assertEqual(data["symbol"]["qualname"], "mixins.BaseMixin.handle")

    def test_readonly_directory_fallback_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
            os.chmod(root, 0o555)
            try:
                code, out = run_cli("map", tmp, "--json")
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(out)["total_symbols"], 1)
                self.assertFalse((root / ".pyndex.db").exists())
            finally:
                os.chmod(root, 0o755)

    def test_super_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                "class Base:\n"
                "    def invoke(self, x):\n"
                "        return x\n\n"
                "class Child(Base):\n"
                "    def invoke(self, x):\n"
                "        return super().invoke(x)\n",
                encoding="utf-8",
            )
            code, out = run_cli("read", "Base.invoke", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["symbol"]["start_line"], 2)

            # Child.invoke -> Base.invoke via super() is [exact], not self-loop
            code, out = run_cli("impact", "Base.invoke", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            impacted = [i["qualname"] for i in json.loads(out)["impacted"]]
            self.assertEqual(impacted, ["app.Child.invoke"])

    def test_hostile_files_unicode_spaces_and_broken_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "sp ace"
            sub.mkdir()
            (sub / "café.py").write_text("def brew():\n    return 'ok'\n", encoding="utf-8")
            (root / "binary.py").write_bytes(b"\xff\xfe\x00\x00invalid_utf8")
            os.symlink(root / "does_not_exist.py", root / "broken_link.py")

            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            data = json.loads(out)
            statuses = {f["path"]: f["status"] for f in data["files"]}
            self.assertEqual(statuses["sp ace/café.py"], "ok")
            self.assertIn("UnicodeDecodeError", statuses["binary.py"])

    def test_chained_call_does_not_crash_ast_extractor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".bench" / "ignored").mkdir(parents=True)
            (root / ".bench" / "ignored" / "huge.py").write_text("def ignored():\n    pass\n", encoding="utf-8")
            (root / "chained.py").write_text(
                "def get_loop():\n    return None\n\ndef call_soon():\n    return None\n\n"
                "def schedule():\n    get_loop().call_soon()\n",
                encoding="utf-8",
            )
            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["total_symbols"], 3)

            # Chained get_loop().call_soon() must NOT falsely match same-module call_soon as exact
            code, out = run_cli("impact", "chained.call_soon", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["impacted"], [])

    def test_like_wildcard_and_zero_depth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mod.py").write_text(
                "def a_b():\n    return 1\n\ndef axb():\n    return a_b()\n",
                encoding="utf-8",
            )
            code, out = run_cli("read", "a_b", "--dir", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["symbol"]["qualname"], "mod.a_b")

            code, out = run_cli("impact", "mod.a_b", "--dir", tmp, "--depth", "0", "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["impacted"], [])


class TestMCPServer(unittest.TestCase):
    """Live subprocess tests for the MCP 2026-07-28 stdio server."""

    def test_reexport_and_nested_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("from .impl import helper\n", encoding="utf-8")
            (pkg / "impl.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
            (root / "app.py").write_text(
                "from pkg import helper\n\n"
                "def outer():\n"
                "    def inner():\n"
                "        return helper()\n"
                "    return inner()\n",
                encoding="utf-8",
            )
            code, out = run_cli("read", "pkg.impl.helper", "--dir", tmp, "--neighbors", "--json")
            self.assertEqual(code, 0)
            callers = [(c["qualname"], c["confidence"]) for c in json.loads(out)["callers"]]
            self.assertIn(("app.outer.inner", "exact"), callers)

            code, out = run_cli("read", "app.outer.inner", "--dir", tmp, "--neighbors", "--json")
            self.assertEqual(code, 0)
            callers = [(c["qualname"], c["confidence"]) for c in json.loads(out)["callers"]]
            self.assertIn(("app.outer", "exact"), callers)

    def test_src_layout_strips_leading_src(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "mylib"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "core.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
            (pkg / "cli.py").write_text("from mylib.core import greet\n\ndef run():\n    return greet()\n", encoding="utf-8")
            code, out = run_cli("read", "mylib.core.greet", "--dir", tmp, "--neighbors", "--json")
            self.assertEqual(code, 0)
            callers = [(c["qualname"], c["confidence"]) for c in json.loads(out)["callers"]]
            self.assertIn(("mylib.cli.run", "exact"), callers)

    def test_corrupt_db_fallback_and_missing_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            (root / ".pyndex.db").write_bytes(b"corrupt sqlite header bytes")
            code, out = run_cli("map", tmp, "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["total_symbols"], 1)

            with self.assertRaises(SystemExit) as ctx:
                run_cli("map", str(root / "missing_dir"))
            self.assertEqual(ctx.exception.code, 2)

    def test_mcp_protocol_lifecycle_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "svc.py").write_text(
                "def leaf():\n    return 1\n\ndef entry():\n    return leaf()\n", encoding="utf-8"
            )
            script = str(Path(pyndex.__file__).resolve())
            proc = subprocess.Popen(
                [sys.executable, script, "mcp", tmp],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                requests = [
                    json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize"}),
                    json.dumps({"jsonrpc": "2.0", "id": 1, "method": "server/discover"}),
                    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                    json.dumps({
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "repo_impact", "arguments": {"symbol": "leaf"}},
                    }),
                    json.dumps({
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {"name": "repo_read", "arguments": {"symbol": "missing_sym"}},
                    }),
                    json.dumps({
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "repo_impact", "arguments": {"symbol": "leaf", "depth": "bad"}},
                    }),
                    "{bad json",
                    json.dumps({"jsonrpc": "2.0", "id": 6, "method": "unknown/method"}),
                    json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": []}),
                    json.dumps({
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "tools/call",
                        "params": {"name": "repo_map", "arguments": 0},
                    }),
                ]
                out, err = proc.communicate("\n".join(requests) + "\n", timeout=5)
                self.assertEqual(proc.returncode, 0, msg=err)
                resps = [json.loads(line) for line in out.strip().splitlines()]
                self.assertEqual(len(resps), 10)

                # 0. initialize
                init = resps[0]["result"]
                self.assertEqual(init["protocolVersion"], "2025-11-25")
                self.assertEqual(init["capabilities"], {"tools": {}})
                self.assertEqual(init["serverInfo"]["name"], "pyndex")

                # 1. server/discover
                d = resps[1]["result"]
                self.assertEqual(d["resultType"], "complete")
                self.assertEqual(d["supportedVersions"], ["2026-07-28"])
                self.assertEqual(d["ttlMs"], 0)
                self.assertEqual(d["cacheScope"], "private")
                self.assertIn("io.modelcontextprotocol/serverInfo", d["_meta"])

                # 2. tools/list
                tl = resps[2]["result"]
                tool_names = {t["name"] for t in tl["tools"]}
                self.assertEqual(tool_names, {"repo_map", "repo_read", "repo_impact"})

                # 3. tools/call valid
                tc = resps[3]["result"]
                self.assertEqual(tc["resultType"], "complete")
                self.assertEqual(tc["structuredContent"]["impacted"][0]["qualname"], "svc.entry")

                # 4. tools/call tool error & 5. bad MCP args caught as isError
                self.assertTrue(resps[4]["result"]["isError"])
                self.assertTrue(resps[5]["result"]["isError"])

                # 6. Parse error -32700, 7. Method not found -32601, 8-9. Falsy non-dict params/args -32602
                self.assertEqual(resps[6]["error"]["code"], -32700)
                self.assertEqual(resps[7]["error"]["code"], -32601)
                self.assertEqual(resps[8]["error"]["code"], -32602)
                self.assertEqual(resps[9]["error"]["code"], -32602)
            finally:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    unittest.main()
