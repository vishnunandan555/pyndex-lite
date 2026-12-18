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


if __name__ == "__main__":
    unittest.main()
