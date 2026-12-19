#!/usr/bin/env python3
"""Fair, reproducible benchmark: pyndex vs. targeted grep + context-window reads (0 Sprint lines)."""

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "tests" / "fixtures" / "sample_app"


def baseline_search_and_read(target_dir: Path, symbol: str) -> tuple[int, float]:
    """Simulate a fair targeted grep + minimal +/-15-line context read per hit."""
    short = symbol.rsplit(".", 1)[-1]
    pattern = re.compile(rf"\b{re.escape(short)}\b")
    t0 = time.perf_counter()
    chars = 0
    for py_file in sorted(target_dir.rglob("*.py")):
        if any(part in {".git", "__pycache__", ".venv", "venv"} for part in py_file.parts):
            continue
        lines = py_file.read_text(encoding="utf-8", errors="replace").splitlines()
        hits = [idx for idx, ln in enumerate(lines) if pattern.search(ln)]
        if not hits:
            continue
        chars += sum(len(lines[idx]) + 1 for idx in hits)
        seen_ranges: set[int] = set()
        for idx in hits:
            lo, hi = max(0, idx - 15), min(len(lines), idx + 16)
            for line_no in range(lo, hi):
                if line_no not in seen_ranges:
                    seen_ranges.add(line_no)
                    chars += len(lines[line_no]) + 1
    return chars, time.perf_counter() - t0


def pyndex_workflow(target_dir: Path, symbol: str) -> tuple[int, float]:
    """Run pyndex map + impact + read --neighbors and measure emitted chars & time."""
    script = str(ROOT / "pyndex.py")
    cmds = [
        [sys.executable, script, "map", str(target_dir), "--top", "15"],
        [sys.executable, script, "impact", symbol, "--dir", str(target_dir), "--depth", "3"],
        [sys.executable, script, "read", symbol, "--dir", str(target_dir), "--neighbors"],
    ]
    t0 = time.perf_counter()
    chars = sum(len(subprocess.check_output(cmd, text=True)) for cmd in cmds)
    return chars, time.perf_counter() - t0


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark pyndex vs. targeted grep + context reads")
    parser.add_argument("--dir", default=str(DEFAULT_DIR), help="Target Python directory")
    parser.add_argument("--symbol", default="verify_token", help="Target symbol to trace")
    args = parser.parse_args()
    target = Path(args.dir).resolve()

    base_chars, base_s = baseline_search_and_read(target, args.symbol)
    py_chars, py_s = pyndex_workflow(target, args.symbol)
    if base_chars:
        pct = abs(1.0 - (py_chars / base_chars)) * 100.0
        delta_str = f"{pct:.1f}% fewer characters" if py_chars <= base_chars else f"{pct:.1f}% more characters"
    else:
        delta_str = "0.0% fewer characters"

    print(f"Target:   {target} (symbol: {args.symbol})")
    print(f"Baseline: {base_chars:7d} chars (~{base_chars // 4:5d} tokens) in {base_s:.3f}s")
    print(f"Pyndex:   {py_chars:7d} chars (~{py_chars // 4:5d} tokens) in {py_s:.3f}s")
    print(f"Delta:    {delta_str}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
