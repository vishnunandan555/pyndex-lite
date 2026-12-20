#!/usr/bin/env python3
"""Reproducible stdlib-only benchmark suite for pyndex.py (0 Sprint lines)."""

from __future__ import annotations

import argparse
import ast
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / ".bench"
OUT_DIR = ROOT / "benchmarks"
PYNDEX = ROOT / "pyndex.py"

REPOS = [
    {"name": "requests", "url": "https://github.com/psf/requests.git",
     "sha": "76dfda3dbbe33933fa68700320ad889a3b97aa6a", "pkg": "src/requests", "role": "main"},
    {"name": "click", "url": "https://github.com/pallets/click.git",
     "sha": "656c391b60c93f2cb052967f7e9c66a8d678900d", "pkg": "src/click", "role": "main"},
    {"name": "httpx", "url": "https://github.com/encode/httpx.git",
     "sha": "e347fb5e93b91f7cf63a575f595f33db8d90fe20", "pkg": "httpx", "role": "main"},
    {"name": "rich", "url": "https://github.com/Textualize/rich.git",
     "sha": "7d1483398facc2a90e7dd247cf5a355980fb2d97", "pkg": "rich", "role": "main"},
    {"name": "pytest", "url": "https://github.com/pytest-dev/pytest.git",
     "sha": "eb4ba9cd0cc3d53ee2887395590dba084c01fd1f", "pkg": "src/_pytest", "role": "main"},
    {"name": "flask", "url": "https://github.com/pallets/flask.git",
     "sha": "49943b5a94413a530761350f04e896f76e8d620e", "pkg": "src/flask", "role": "optional"},
    {"name": "django", "url": "https://github.com/django/django.git",
     "sha": "75c356457b9c742933124e6dc2eb7422135c5c30", "pkg": "django", "role": "stress"},
]


def run_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[str, float]:
    t0 = time.perf_counter()
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True)
    return res.stdout, time.perf_counter() - t0


def verify_sha(repo_dir: Path, expected_sha: str) -> str:
    sha = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()
    if sha != expected_sha:
        raise RuntimeError(f"{repo_dir.name}: expected {expected_sha}, got {sha}")
    return sha


def fetch_repos() -> None:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    for r in REPOS:
        dest = BENCH_DIR / r["name"]
        if not dest.exists():
            print(f"Fetching {r['name']} @ {r['sha'][:10]}...")
            subprocess.run(["git", "clone", "--no-checkout", "--filter=blob:none", r["url"], str(dest)], check=True)
            subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", r["sha"]], check=True)
            subprocess.run(["git", "-C", str(dest), "checkout", r["sha"]], check=True)
        else:
            cur = subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
            if cur != r["sha"]:
                print(f"Updating {r['name']} to {r['sha'][:10]}...")
                subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", r["sha"]], check=True)
                subprocess.run(["git", "-C", str(dest), "checkout", r["sha"]], check=True)
        verify_sha(dest, r["sha"])
        print(f"  OK {r['name']}: {r['sha']}")


def iter_py_files(pkg_dir: Path) -> list[Path]:
    out = []
    for dp, dns, fns in os.walk(pkg_dir):
        dns[:] = sorted(d for d in dns if d not in {".git", "__pycache__", ".venv", "venv"})
        for fn in sorted(fns):
            if fn.endswith(".py"):
                out.append(Path(dp) / fn)
    return out


def sample_symbols(pkg_dir: Path, count: int = 10) -> list[dict]:
    defs_by_name: dict[str, list[dict]] = {}
    calls_by_name: dict[str, list[dict]] = {}

    for path in iter_py_files(pkg_dir):
        src = path.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(path))
        except SyntaxError:
            continue
        rel = path.relative_to(pkg_dir).as_posix()

        def walk_node(stmts: list[ast.stmt], scope: list[str], enclosing_fn: str | None) -> None:
            for st in stmts:
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    defs_by_name.setdefault(st.name, []).append({
                        "name": st.name,
                        "qual": ".".join([*scope, st.name]),
                        "file": rel,
                        "line": st.lineno,
                    })
                    walk_node(st.body, [*scope, st.name], st.name)
                elif isinstance(st, ast.ClassDef):
                    walk_node(st.body, [*scope, st.name], enclosing_fn)
                else:
                    for n in ast.walk(st):
                        if isinstance(n, ast.Call):
                            cname = (n.func.id if isinstance(n.func, ast.Name) else
                                     n.func.attr if isinstance(n.func, ast.Attribute) else None)
                            if cname:
                                calls_by_name.setdefault(cname, []).append({
                                    "caller": enclosing_fn or "<module>",
                                    "file": rel,
                                    "line": n.lineno,
                                })

        walk_node(tree.body, [], None)

    candidates = []
    for name, defs in sorted(defs_by_name.items()):
        if name.startswith("_") or len(defs) != 1:
            continue
        d = defs[0]
        sites = [c for c in calls_by_name.get(name, []) if not (c["file"] == d["file"] and c["line"] == d["line"])]
        if 3 <= len(sites) <= 25:
            ref_callers = sorted({c["caller"] for c in sites if c["caller"] != "<module>"})
            candidates.append({
                "name": name,
                "qual": d["qual"],
                "file": d["file"],
                "line": d["line"],
                "call_sites": len(sites),
                "ref_callers": ref_callers,
            })

    rng = random.Random(2026)
    rng.shuffle(candidates)
    return candidates[:count]


def baseline_b1_b2(files_cache: dict[str, list[str]], sym: str) -> tuple[int, int, set[str]]:
    """Return (b1_chars, b2_chars, enclosing_fns_from_ast_hits) using pure Python."""
    pat = re.compile(rf"\b{re.escape(sym)}\b")
    b1_chars = 0
    b2_chars = 0
    hit_files: list[str] = []
    for rel, lines in files_cache.items():
        hits = [i for i, ln in enumerate(lines) if pat.search(ln)]
        if not hits:
            continue
        hit_files.append(rel)
        b2_chars += sum(len(ln) + 1 for ln in lines)
        intervals: list[tuple[int, int]] = []
        for idx in hits:
            lo, hi = max(0, idx - 15), min(len(lines), idx + 16)
            if intervals and lo <= intervals[-1][1]:
                intervals[-1] = (intervals[-1][0], max(intervals[-1][1], hi))
            else:
                intervals.append((lo, hi))
        for lo, hi in intervals:
            b1_chars += sum(len(lines[k]) + 1 for k in range(lo, hi))
    return b1_chars, b2_chars, set(hit_files)


def enclosing_fn_map(pkg_dir: Path) -> dict[str, list[tuple[int, int, str]]]:
    spans: dict[str, list[tuple[int, int, str]]] = {}
    for path in iter_py_files(pkg_dir):
        src = path.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        rel = path.relative_to(pkg_dir).as_posix()
        items: list[tuple[int, int, str]] = []
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                items.append((n.lineno, n.end_lineno or n.lineno, n.name))
        spans[rel] = sorted(items, key=lambda x: (x[1] - x[0]))
    return spans


def enclosing_callers_for_hits(files_cache: dict[str, list[str]], spans: dict[str, list[tuple[int, int, str]]],
                               sym: str) -> list[str]:
    pat = re.compile(rf"\b{re.escape(sym)}\b")
    found: list[str] = []
    seen: set[str] = set()
    for rel, lines in files_cache.items():
        for idx, ln in enumerate(lines, 1):
            if pat.search(ln):
                for lo, hi, fn in spans.get(rel, []):
                    if lo <= idx <= hi:
                        if fn not in seen and fn != sym:
                            seen.add(fn)
                            found.append(fn)
                        break
    return found[:10]


def baseline_t2(files_cache: dict[str, list[str]], spans: dict[str, list[tuple[int, int, str]]],
                sym: str) -> tuple[int, int, int]:
    """Return (b1_chars, b2_chars, num_cmds) for 2-hop impact baseline."""
    b1_h1, b2_h1, _ = baseline_b1_b2(files_cache, sym)
    hop1_fns = enclosing_callers_for_hits(files_cache, spans, sym)
    b1_tot, b2_tot = b1_h1, b2_h1
    cmds = 1
    for fn in hop1_fns:
        b1_2, b2_2, _ = baseline_b1_b2(files_cache, fn)
        b1_tot += b1_2
        b2_tot += b2_2
        cmds += 1
    return b1_tot, b2_tot, cmds


def baseline_t3(pkg_dir: Path, files_cache: dict[str, list[str]]) -> int:
    chars = 0
    for rel, lines in files_cache.items():
        chars += len(rel) + 1
        src = "\n".join(lines)
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for st in tree.body:
            if isinstance(st, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                chars += len(lines[st.lineno - 1]) + 1
    return chars


def median_pyndex(args: list[str]) -> tuple[str, float]:
    times = []
    out = ""
    for _ in range(3):
        out, dt = run_cmd([sys.executable, str(PYNDEX), *args])
        times.append(dt)
    return out, statistics.median(times)


def parse_impact_depth1(text: str) -> tuple[set[str], set[str]]:
    """Return (all_depth1_short_names, exact_depth1_short_names)."""
    all_d1: set[str] = set()
    exact_d1: set[str] = set()
    for ln in text.splitlines()[1:]:
        if ln.startswith("  - ["):
            conf = "exact" if "[exact]" in ln else "candidate"
            qual = ln.split("] ", 1)[1].split(" (", 1)[0]
            short = qual.rsplit(".", 1)[-1]
            all_d1.add(short)
            if conf == "exact":
                exact_d1.add(short)
    return all_d1, exact_d1


def reduction_pct(tool_val: int, base_val: int) -> float:
    return (1.0 - (tool_val / base_val)) * 100.0 if base_val else 0.0


def summarize_vals(vals: list[float]) -> dict:
    return {
        "median": round(statistics.median(vals), 1),
        "mean": round(statistics.mean(vals), 1),
        "min": round(min(vals), 1),
        "max": round(max(vals), 1),
    }


def run_suite(include_optional: bool = True) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    symbols_map: dict[str, list[dict]] = {}
    results: dict = {"repos": {}, "index_times": {}, "overall": {}}

    active_repos = [r for r in REPOS if r["role"] == "main" or (include_optional and r["role"] == "optional")]

    # Freeze symbol sampling BEFORE running pyndex on any symbol
    for r in active_repos:
        repo_dir = BENCH_DIR / r["name"]
        verify_sha(repo_dir, r["sha"])
        pkg_dir = repo_dir / r["pkg"]
        symbols_map[r["name"]] = sample_symbols(pkg_dir, 10)
    (OUT_DIR / "symbols.json").write_text(json.dumps(symbols_map, indent=2), encoding="utf-8")

    # Measure cold & warm index times (including django stress test)
    for r in REPOS:
        if r["role"] == "optional" and not include_optional:
            continue
        repo_dir = BENCH_DIR / r["name"]
        if not repo_dir.exists():
            continue
        pkg_dir = repo_dir / r["pkg"]
        db = pkg_dir / ".pyndex.db"
        if db.exists():
            db.unlink()
        _, cold_s = run_cmd([sys.executable, str(PYNDEX), "map", str(pkg_dir), "--top", "30"])
        _, warm_s = run_cmd([sys.executable, str(PYNDEX), "map", str(pkg_dir), "--top", "30"])
        py_files = iter_py_files(pkg_dir)
        loc = sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for p in py_files)
        results["index_times"][r["name"]] = {
            "sha": r["sha"], "pkg": r["pkg"], "role": r["role"],
            "files": len(py_files), "loc": loc,
            "cold_s": round(cold_s, 3), "warm_s": round(warm_s, 3),
        }

    all_t1_b1, all_t1_b2, all_t2_b1, all_t2_b2 = [], [], [], []
    all_recalls, all_prec_all, all_prec_exact = [], [], []
    t1_losses, t2_losses, total_syms = 0, 0, 0

    for r in active_repos:
        name = r["name"]
        pkg_dir = BENCH_DIR / name / r["pkg"]
        files_cache = {
            p.relative_to(pkg_dir).as_posix(): p.read_text(encoding="utf-8", errors="replace").splitlines()
            for p in iter_py_files(pkg_dir)
        }
        spans = enclosing_fn_map(pkg_dir)

        # T3 orientation
        t3_base_chars = baseline_t3(pkg_dir, files_cache)
        t3_out, t3_s = median_pyndex(["map", str(pkg_dir), "--top", "30"])
        t3_tool_chars = len(t3_out)

        sym_rows = []
        for s in symbols_map[name]:
            sym = s["name"]
            total_syms += 1

            # T1 read-with-context
            t0 = time.perf_counter()
            b1_c, b2_c, _ = baseline_b1_b2(files_cache, sym)
            b1_t1_s = time.perf_counter() - t0
            t1_out, t1_s = median_pyndex(["read", sym, "--dir", str(pkg_dir), "--neighbors"])
            t1_tool_c = len(t1_out)
            r_t1_b1 = reduction_pct(t1_tool_c, b1_c)
            r_t1_b2 = reduction_pct(t1_tool_c, b2_c)
            if t1_tool_c > b1_c:
                t1_losses += 1
            all_t1_b1.append(r_t1_b1)
            all_t1_b2.append(r_t1_b2)

            # T2 impact
            t0 = time.perf_counter()
            b1_2c, b2_2c, b_cmds = baseline_t2(files_cache, spans, sym)
            b1_t2_s = time.perf_counter() - t0
            t2_out, t2_s = median_pyndex(["impact", sym, "--dir", str(pkg_dir), "--depth", "2"])
            t2_tool_c = len(t2_out)
            r_t2_b1 = reduction_pct(t2_tool_c, b1_2c)
            r_t2_b2 = reduction_pct(t2_tool_c, b2_2c)
            if t2_tool_c > b1_2c:
                t2_losses += 1
            all_t2_b1.append(r_t2_b1)
            all_t2_b2.append(r_t2_b2)

            # Quality (T2 depth-1 callers vs AST reference proxy)
            ref = set(s["ref_callers"])
            d1_all, d1_exact = parse_impact_depth1(t2_out)
            recall = len(ref & d1_all) / len(ref) if ref else 1.0
            prec_all = len(ref & d1_all) / len(d1_all) if d1_all else (1.0 if not ref else 0.0)
            prec_ex = len(ref & d1_exact) / len(d1_exact) if d1_exact else (1.0 if not ref else 0.0)
            all_recalls.append(recall)
            all_prec_all.append(prec_all)
            all_prec_exact.append(prec_ex)

            sym_rows.append({
                "symbol": sym, "qual": s["qual"], "call_sites": s["call_sites"],
                "t1": {"b1_chars": b1_c, "b2_chars": b2_c, "tool_chars": t1_tool_c,
                       "red_b1": round(r_t1_b1, 1), "red_b2": round(r_t1_b2, 1),
                       "base_s": round(b1_t1_s, 4), "tool_s": round(t1_s, 3)},
                "t2": {"b1_chars": b1_2c, "b2_chars": b2_2c, "tool_chars": t2_tool_c,
                       "base_cmds": b_cmds, "tool_cmds": 1,
                       "red_b1": round(r_t2_b1, 1), "red_b2": round(r_t2_b2, 1),
                       "base_s": round(b1_t2_s, 4), "tool_s": round(t2_s, 3)},
                "quality": {"ref": len(ref), "found_all": len(d1_all), "found_exact": len(d1_exact),
                            "recall": round(recall, 3), "prec_all": round(prec_all, 3),
                            "prec_exact": round(prec_ex, 3)},
            })

        results["repos"][name] = {
            "t3": {"base_chars": t3_base_chars, "tool_chars": t3_tool_chars,
                   "red": round(reduction_pct(t3_tool_chars, t3_base_chars), 1), "tool_s": round(t3_s, 3)},
            "t1_b1": summarize_vals([x["t1"]["red_b1"] for x in sym_rows]),
            "t1_b2": summarize_vals([x["t1"]["red_b2"] for x in sym_rows]),
            "t2_b1": summarize_vals([x["t2"]["red_b1"] for x in sym_rows]),
            "t2_b2": summarize_vals([x["t2"]["red_b2"] for x in sym_rows]),
            "t1_losses": sum(1 for x in sym_rows if x["t1"]["tool_chars"] > x["t1"]["b1_chars"]),
            "t2_losses": sum(1 for x in sym_rows if x["t2"]["tool_chars"] > x["t2"]["b1_chars"]),
            "avg_recall": round(statistics.mean(x["quality"]["recall"] for x in sym_rows), 3),
            "avg_prec_all": round(statistics.mean(x["quality"]["prec_all"] for x in sym_rows), 3),
            "avg_prec_exact": round(statistics.mean(x["quality"]["prec_exact"] for x in sym_rows), 3),
            "symbols": sym_rows,
        }

    results["overall"] = {
        "total_symbols": total_syms,
        "t1_b1": summarize_vals(all_t1_b1), "t1_b2": summarize_vals(all_t1_b2),
        "t2_b1": summarize_vals(all_t2_b1), "t2_b2": summarize_vals(all_t2_b2),
        "t1_losses": t1_losses, "t2_losses": t2_losses,
        "t1_loss_pct": round(t1_losses / total_syms * 100, 1),
        "t2_loss_pct": round(t2_losses / total_syms * 100, 1),
        "avg_recall": round(statistics.mean(all_recalls), 3),
        "avg_prec_all": round(statistics.mean(all_prec_all), 3),
        "avg_prec_exact": round(statistics.mean(all_prec_exact), 3),
    }

    (OUT_DIR / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    write_markdown_report(results)
    print(f"Wrote {OUT_DIR / 'results.json'} and {OUT_DIR / 'RESULTS.md'}")


def write_markdown_report(res: dict) -> None:
    ov = res["overall"]
    lines = [
        "# Reproducible Benchmark Results (`tests/benchmark_suite.py`)",
        "",
        "Token estimates use `~chars / 4` (approximate). Baselines are pure-Python regex word searches (`\\bX\\b`) "
        "with `±15`-line merged context windows (**B1**) or whole files containing `X` (**B2**).",
        "Reference callers for T2 quality are enclosing functions of `ast.Call` sites found during sampling "
        "(a name-based proxy; not a full semantic oracle).",
        "",
        "## Overall Summary",
        "",
        f"- **Symbols tested:** {ov['total_symbols']} across {len(res['repos'])} repositories (10 per repo, `random.Random(2026)`)",
        f"- **T1 (`read --neighbors`) vs B1:** median **{ov['t1_b1']['median']}%** (mean {ov['t1_b1']['mean']}%, min {ov['t1_b1']['min']}%, max {ov['t1_b1']['max']}%) | losses vs B1: **{ov['t1_losses']}/{ov['total_symbols']} ({ov['t1_loss_pct']}%)**",
        f"- **T1 (`read --neighbors`) vs B2:** median **{ov['t1_b2']['median']}%** (mean {ov['t1_b2']['mean']}%, min {ov['t1_b2']['min']}%, max {ov['t1_b2']['max']}%)",
        f"- **T2 (`impact --depth 2`) vs B1:** median **{ov['t2_b1']['median']}%** (mean {ov['t2_b1']['mean']}%, min {ov['t2_b1']['min']}%, max {ov['t2_b1']['max']}%) | losses vs B1: **{ov['t2_losses']}/{ov['total_symbols']} ({ov['t2_loss_pct']}%)**",
        f"- **T2 (`impact --depth 2`) vs B2:** median **{ov['t2_b2']['median']}%** (mean {ov['t2_b2']['mean']}%, min {ov['t2_b2']['min']}%, max {ov['t2_b2']['max']}%)",
        f"- **T2 Depth-1 Quality (vs name-based AST proxy):** recall **{ov['avg_recall']:.1%}**, precision (all) **{ov['avg_prec_all']:.1%}**, precision (`[exact]` only) **{ov['avg_prec_exact']:.1%}**",
        "",
        "## Index Time Table (Cold vs Warm)",
        "",
        "| Repo | Role | Package | Files | LOC | Cold Index (s) | Warm Query (s) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for name, idx in res["index_times"].items():
        lines.append(f"| `{name}` (`{idx['sha'][:7]}`) | {idx['role']} | `{idx['pkg']}` | {idx['files']} | {idx['loc']:,} | {idx['cold_s']:.3f}s | {idx['warm_s']:.3f}s |")

    lines.extend([
        "",
        "## Per-Repository Results (T1, T2, T3 & Quality)",
        "",
        "| Repo | T1 vs B1 (med / mean / min / max) | T1 Losses | T2 vs B1 (med / mean / min / max) | T2 Losses | T3 `map` vs Defs | Recall | Prec (All) | Prec (`[exact]`) |",
        "| :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ])
    for name, r in res["repos"].items():
        t1, t2 = r["t1_b1"], r["t2_b1"]
        lines.append(
            f"| `{name}` | {t1['median']}% / {t1['mean']}% / {t1['min']}% / {t1['max']}% | {r['t1_losses']}/10 | "
            f"{t2['median']}% / {t2['mean']}% / {t2['min']}% / {t2['max']}% | {r['t2_losses']}/10 | "
            f"{r['t3']['red']}% ({r['t3']['tool_chars']} vs {r['t3']['base_chars']}) | "
            f"{r['avg_recall']:.1%} | {r['avg_prec_all']:.1%} | {r['avg_prec_exact']:.1%} |"
        )

    lines.extend(["", "## Worst 3 Symbols per Repo (Lowest T2 Reduction vs B1)", ""])
    for name, r in res["repos"].items():
        lines.append(f"### `{name}`")
        worst = sorted(r["symbols"], key=lambda x: x["t2"]["red_b1"])[:3]
        for w in worst:
            t2, q = w["t2"], w["quality"]
            reason = ("large candidate fan-out or multi-hop expansion" if q["found_all"] > q["ref"]
                      else "few baseline grep hits so fixed pyndex header is larger")
            lines.append(
                f"- `{w['qual']}` ({w['call_sites']} sites): T2 **{t2['red_b1']}%** "
                f"({t2['tool_chars']} vs {t2['b1_chars']} B1 chars), recall {q['recall']:.0%} "
                f"({q['found_all']} found vs {q['ref']} ref) — *{reason}*"
            )
        lines.append("")

    lines.extend([
        "## What This Does Not Measure",
        "",
        "- **LLM answer quality & reasoning tokens:** Measures context character/token volume and static caller recall/precision, not end-to-end LLM task accuracy or thinking tokens.",
        "- **Non-call usages:** References in type annotations, decorators, class attributes, strings, or comments are not indexed as call edges.",
        "- **Dynamic dispatch:** Calls via `getattr`, callbacks, plugin hooks, monkey-patching, or `import *` cannot be resolved statically.",
    ])
    (OUT_DIR / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="Shallow-fetch pinned repos into .bench/")
    ap.add_argument("--no-optional", action="store_true", help="Skip optional flask repo")
    args = ap.parse_args()
    if args.fetch:
        fetch_repos()
    else:
        run_suite(include_optional=not args.no_optional)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
