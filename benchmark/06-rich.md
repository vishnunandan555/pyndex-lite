# Benchmark Report 6: `Textualize/rich`

- **Target:** `.bench/rich` (commit `7d14833`, `100` `.py` files in `rich/`)
- **Agents:**
  - **Pyndex Agent (`240938b3`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`) + `read_file` fallback where needed.
  - **Standard Agent (`9679ac6b`):** `standard_bench_agent` using standard codebase exploration tools.
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map repository architecture, core classes/protocols, and end-to-end rendering pipeline (`Console.print` → `render` → `Segment` → terminal output).
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, rendering/width/ANSI/concurrency pitfalls, or subtle failure modes in `rich/`.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 26 (`6` shell, `19` `read_file`, `1` `send_message`) | 42 (`39` shell, `2` `read_file`, `1` `send_message`) | +61.5% (`read_file` **-89.5%**) |
| **Tool Output Volume (Chars)** | 111,571 chars (~27,892 tok) | 113,327 chars (~28,331 tok) | +1.6% |
| **Tool Output Lines** | 3,015 lines | 2,456 lines | **-18.5%** |
| **LLM New Input Tokens** | 57,517 | 61,203 | +6.4% |
| **LLM Total Input Tokens** (new + cached) | 493,330 | 470,767 | **-4.6%** |
| **LLM Output Tokens** | 12,822 | 13,038 | +1.7% |
| **Wall Time** | 86.0s | 87.0s | +1.2% |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents mapped `Console`, `ConsoleOptions`, `RichCast` (`__rich__`), `ConsoleRenderable` (`__rich_console__`), `Measurement` (`__rich_measure__`), `Segment`, `Text`, `Style`, `Live`, and the full `Console.print` → `_collect_renderables` → `render` → `_write_buffer` pipeline. The Pyndex agent used **2 `read_file` calls** vs. **19** for the Standard agent.

### Test 2 — Bugs & Edge Cases Found (Pyndex: 7, Standard: 9)
- **Shared findings (4):**
  1. `ZeroDivisionError` & `IndexError` in `rich/cells.py:_split_text` when `cell_length == 0` or `cell_position > cell_length`.
  2. `rich/cells.py:set_cell_size` single-cell fast path runs before `if total <= 0`, breaking negative `total` (and `Text.truncate(0, overflow="ellipsis")`).
  3. `Console._enter_buffer` / `_exit_buffer` / `_buffer` mutated outside `self._lock` in concurrent `Live._RefreshThread` + `Console.print` usage (`rich/console.py`).
  4. `rich/markup.py:render` ignores `emoji_variant` when `[` is present.
- **Unique to Pyndex Agent (3):**
  - `Style._make_ansi_codes` caches `self._ansi` without keying on `color_system`, poisoning shared `Style` instances across consoles (`rich/style.py:344-385, 694-718`).
  - `Segment.simplify` merges `style=None` control segments with following `style=None` text segments, silently dropping `last_segment.control` (`rich/segment.py:538-562`).
  - `Text.wrap` checks `overflow == "ignore"` instead of `wrap_overflow == "ignore"`, ignoring `self.overflow` (`rich/text.py:1209-1219`).
- **Unique to Standard Agent (5):**
  - `cells.chop_cells` `ValueError` on `width <= 0` and 2-cell wide char overflow at `width == 1` (`rich/cells.py:341-352`).
  - `Segment.set_shape` ignoring `height=0` and overwriting `shaped_lines` with uncropped `lines` (`rich/segment.py:433-443`).
  - `Segment.adjust_line_length` dropping trailing control segments after cropping (`rich/segment.py:359-369`).
  - `AnsiDecoder` missing BEL-terminated OSC sequences and dropping earlier SGR state on `\r` (`rich/ansi.py:10-16, 139`).
  - `FileProxy.write` returning `len(remainder)` (`0` on trailing `\n`) and `markup.render` mishandling unclosed `@` action tags (`rich/file_proxy.py:29-48`, `rich/markup.py:224-228`).

---

## Relevant Limits Observed on This Repo
- **Module-level callable assignments not indexed:** `_is_single_cell_widths = _SINGLE_CELLS.issuperset` (`rich/cells.py:34`) is not a `def`/`class`, so `pyndex read _is_single_cell_widths` returned `Symbol not found`, requiring a `read_file` fallback.
- **Degree-ranked `map --top N`:** Symbols outside the top-N by degree require direct `pyndex read <Symbol>` queries.
