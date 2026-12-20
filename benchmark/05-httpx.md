# Benchmark Report 5: `encode/httpx`

- **Target:** `.bench/httpx` (commit `e347fb5`, `23` `.py` files in `httpx/`)
- **Agents:**
  - **Pyndex Agent (`129e167d`):** `pyndex_bench_agent` using `pyndex.py` (`map`, `read --neighbors`, `impact`).
  - **Standard Agent (`b32fd2d8`):** `standard_bench_agent` using standard codebase exploration tools.
- **Tasks:**
  1. **Test 1 (Repo Analysis):** Map repository architecture, core classes/functions, and end-to-end sync/async request lifecycle (`Client`/`AsyncClient` → `request` → `send` → `_send_handling_redirects` → `HTTPTransport`/`AsyncHTTPTransport`).
  2. **Test 2 (Problem / Bug Finding):** Identify concrete bugs, edge cases, async/sync resource leaks, or subtle failure modes in `httpx/`.

---

## Measured Metrics (From `transcript_full.jsonl`)

| Metric | Standard Agent | Pyndex Agent | Delta (Pyndex vs. Standard) |
| :--- | ---: | ---: | :--- |
| **Tool Calls** (incl. `send_message`) | 33 (`5` shell, `27` `read_file`, `1` `send_message`) | 71 (`69` shell, `1` `read_file`, `1` `send_message`) | +115.2% (`read_file` **-96.3%**) |
| **Tool Output Volume (Chars)** | 170,345 chars (~42,586 tok) | 169,435 chars (~42,358 tok) | **-0.5%** |
| **Tool Output Lines** | 4,929 lines | 3,719 lines | **-24.5%** |
| **LLM New Input Tokens** | 80,089 | 89,992 | +12.4% |
| **LLM Total Input Tokens** (new + cached) | 680,606 | 961,976 | +41.3% |
| **LLM Output Tokens** | 15,003 | 20,343 | +35.6% |
| **Wall Time** | 102.0s | 129.0s | +26.5% |

---

## Task Quality & Findings Comparison

### Test 1 — Repo Analysis
Both agents mapped the full sync/async twin architecture (`_api.py`, `_client.py`, `_models.py`, `_content.py`, `_multipart.py`, `_decoders.py`, `_auth.py`, `_urls.py`, `_config.py`, `_transports/`). The Pyndex agent completed the entire analysis with **only 1 `read_file` call** (vs. **27** for the Standard agent) and reported that no fallback to grep or full-file reads was needed.

### Test 2 — Bugs & Edge Cases Found (9 each)
- **Shared findings (4):**
  1. `BaseClient._merge_url` corrupts URLs when `base_url` has a query string and drops fragments (`httpx/_client.py:391-411`).
  2. `Client.close`/`__exit__` and `AsyncClient.aclose`/`__aexit__` leak mounted transports on error (`httpx/_client.py:1263-1305, 1978-2019`).
  3. `WSGITransport.handle_request` leaks `result` when app raises (`httpx/_transports/wsgi.py:133-142`).
  4. `DigestAuth._build_auth_header` raises raw `KeyError` on unknown algorithms (`httpx/_auth.py:253-258`).
- **Unique to Pyndex Agent (5):**
  - `ResponseStream.close` / `AsyncResponseStream.aclose` do not wrap `httpcore` close calls in `map_httpcore_exceptions()` (`httpx/_transports/default.py:130-132, 274-276`).
  - `MultipartStream.__aiter__` performs blocking synchronous `seek`/`read` file I/O on the async event loop (`httpx/_multipart.py:298-300, 203-218`).
  - `DigestAuth` mutates `_last_challenge` / `_nonce_count` without locking across concurrent tasks/threads (`httpx/_auth.py:193-222, 272`).
  - `Response.iter_raw` / `aiter_raw` do not close the stream in `finally` on early break (`httpx/_models.py:935-959, 1037-1063`).
  - `Auth.sync_auth_flow` does not close inner `flow` generator in `finally` (`httpx/_auth.py:74-85`).
- **Unique to Standard Agent (5):**
  - `Client.__enter__` / `AsyncClient.__aenter__` leak transports if a mount `__enter__` fails.
  - `IteratorByteStream` / `AsyncIteratorByteStream` silently yield `b""` on retry/redirect for non-generator one-shot iterators (`httpx/_content.py:42-90`).
  - `peek_filelike_length` ignores current stream offset (`httpx/_utils.py:95-117`).
  - `DeflateDecoder.decode` disables raw-deflate fallback if first chunk is `b""` (`httpx/_decoders.py:62-75`).
  - `URL.host` skips IDNA decoding for non-leading punycode labels and `NO_PROXY` CIDR ranges don't match subnets (`httpx/_urls.py:194-199`, `httpx/_utils.py:173-198`).

---

## Relevant Limits Observed on This Repo
- **Zero fallbacks required:** `pyndex` covered all symbol lookups and call-graph traces cleanly; the main trade-off was issuing 69 individual CLI calls (`71` total tool calls vs. `33`), which increased total cached LLM tokens despite reducing inspected lines by **24.5%**.
