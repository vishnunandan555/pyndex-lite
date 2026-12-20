# Benchmark Report 2: `psf/requests`

- **Target:** `/tmp/bench_repos/requests` (commit `76dfda3`, `37` `.py` files)
- **Agents:**
  - **Pyndex Agent (`0fb1df11`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`) + `read_file` fallback where needed.
  - **Standard Agent (`8cb973c3`):** `standard_bench_agent` using standard codebase exploration tools.
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map repository architecture, core classes/functions, and end-to-end HTTP request lifecycle (`requests.api` → `Session.request` → `Session.send` / `resolve_redirects` → `HTTPAdapter.send`).
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, resource/connection-handling pitfalls, or subtle failure modes in `src/requests/`.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 20 (`3` shell, `16` `read_file`, `1` `send_message`) | 47 (`44` shell, `2` `read_file`, `1` `send_message`) | +135.0% |
| **Tool Output Volume (Chars)** | 140,671 chars (~35,167 tok) | 178,270 chars (~44,567 tok) | +26.7% |
| **Tool Output Lines** | 3,812 lines | 3,218 lines | **-15.6%** |
| **LLM New Input Tokens** | 64,733 | 131,006 | +102.4% |
| **LLM Total Input Tokens** (new + cached) | 486,557 | 748,410 | +53.8% |
| **LLM Output Tokens** | 11,268 | 13,315 | +18.2% |
| **Wall Time** | 77.0s | 94.0s | +22.1% |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents accurately traced the full request lifecycle across `api.py`, `sessions.py`, `models.py`, `adapters.py`, `auth.py`, `cookies.py`, `utils.py`, and `structures.py`. The Pyndex agent needed only **2 `read_file` calls** (vs. **16** for the Standard agent).

### Test 2 — Bugs & Edge Cases Found (10 each)
- **Shared findings (5):**
  1. `allow_redirects=False` + `stream=True` eagerly consumes and closes redirect responses (`Session.send` → `resolve_redirects`).
  2. Unclosed `Response` on `TooManyRedirects` / read errors in `resolve_redirects` (`src/requests/sessions.py`).
  3. Empty body (`b""` / `io.BytesIO(b"")`) with `super_len == 0` triggering `Transfer-Encoding: chunked` (`src/requests/models.py`).
  4. `super_len` assuming `.mode` exists whenever `.fileno()` succeeds (`src/requests/utils.py`).
  5. `HTTPAdapter.send` omitting `request=request` on direct `ProxyError` (`src/requests/adapters.py:734-735`).
- **Unique to Pyndex Agent (5):**
  - Leaked `zipfile.ZipFile` descriptor in `extract_zipped_paths` (`src/requests/utils.py:313-325`).
  - `HTTPDigestAuth.handle_401` failing to close `r` if `r.content` raises (`src/requests/auth.py:300-301`).
  - `HTTPDigestAuth.build_digest_header` failing on whitespace in comma-separated `qop` (`src/requests/auth.py:243-248`).
  - Thread-unsafe `os.environ` mutation in `should_bypass_proxies` / `set_environ` (`src/requests/utils.py:788-807`).
  - `HTTPAdapter.cert_verify` indexing `cert[1]` without length check (`src/requests/adapters.py:348-351`).
- **Unique to Standard Agent (5):**
  - `api.request()` closing `Session` / `PoolManager` immediately even when `stream=True`.
  - `HTTPAdapter.send` misclassifying retried `ReadTimeoutError` under `MaxRetryError` as `ConnectionError`.
  - Thread-safety hazard in `HTTPAdapter.cert_verify()` mutating shared `HTTPConnectionPool`.
  - `PreparedRequest.prepare_url()` early-returning on `:` when not starting with `"http"`.
  - `Response.iter_lines()` splitting `\r\n` across chunk boundaries into an extra empty line.

---

## Relevant Limits Observed on This Repo
- **Whole-class reads without outline:** Cutting the >60-line class outline (to stay under the 300-line Sprint cap) meant `pyndex read` on huge classes (`Session`, `HTTPAdapter`, `PreparedRequest`) dumped full class bodies, inflating `out_chars` (`178k` vs `140k`) even though `out_lines` was still 15.6% lower (`3,218` vs `3,812`).
- **`@overload` ambiguity:** Cutting the `@overload` stub filter caused `pyndex read Response.iter_content` to fail with `Ambiguous`, forcing a `read_file` fallback.
- **Dynamic `[candidate]` fan-out:** Common method names (`.send`, `.close`, `.get`) produced `[candidate]` edges across unrelated classes that the agent had to filter by inspecting the sliced source.
