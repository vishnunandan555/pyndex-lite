"""Unit and hostile-input tests for pyndex (0 Sprint lines)."""

import json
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


if __name__ == "__main__":
    unittest.main()
