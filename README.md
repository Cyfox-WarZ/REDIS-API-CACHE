# Redis API Cache

Local FastAPI cache-aside gateway for the [Financial RAG Engine v2.1.0](https://github.com/Cyfox-WarZ/FINANCIAL-RAG-ENGINE/tree/v2.1.0). The upstream stays unchanged. `POST /query` returns the original structured response and `X-Cache: HIT`, `MISS` or `BYPASS`. `GET /metadata` proxies the upstream; `/stats` exposes process-local counters; `/health` reports gateway liveness and Redis reachability, not upstream readiness.

## Run (Windows PowerShell)

Prerequisites: Python 3.12, WSL Redis listening on localhost:6379, and RAG API running at localhost:8000 with its existing index and credentials.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`start.ps1` expects the RAG repo at `$HOME\financial-rag`. It derives the cache namespace from the tracked commit and three index artifact hashes. Set `RAG_CONFIG_REV` to a new identifier if runtime model/prompt configuration changes. Restart the gateway when the upstream/index/config changes. For other locations set `RAG_CACHE_VERSION` explicitly and run `.venv\Scripts\python.exe -m uvicorn gateway:app --host 127.0.0.1 --port 8001`. Optional environment settings: `REDIS_URL`, `RAG_API_URL`, `CACHE_TTL` (seconds, default 3600), `UPSTREAM_TIMEOUT` (seconds, default 120). Use a new namespace when switching upstreams. No secrets are required in this repo.

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
.\.venv\Scripts\python.exe benchmark.py
```

## Design and limitations

Keys hash the exact trimmed question and normalized, order-preserving scope, with a versioned namespace. The whole response is cached, including source evidence and positional citations. Only nonempty cited results with valid citation IDs and no missing pairs are eligible; this is not semantic verification or a guaranteed refusal detector. No transient errors are cached. Redis read errors bypass caching; write errors do not block the answer. TTL expires old entries. Stats reset on process restart. No concurrent-miss coalescing, rate limiting, auth, or production deployment; bind to loopback. `MISS` means a lookup did not return a usable value, not a guarantee the result was stored.

Unit tests use fake Redis and mocked upstream HTTP. The live benchmark compares one cold request with 20 warm repetitions, verifies identical payloads and counts upstream requests. Record measured results only after running locally; the cold sample includes any upstream initialization and is not a statistically robust cold-latency distribution. For steady-state results warm the upstream first. 


## Measured performance

Local benchmark: one cold request and 20 identical warm requests.

| Metric | Result |
|---|---:|
| Cold latency | 4027.8 ms |
| Warm median | 8.12 ms |
| Warm p95 | 10.33 ms |
| Cold-to-warm speedup | 496.06x |
| Latency reduction | 99.80% |
| Warm cache hits | 20/20 |
| Upstream executions | 1/21 |

Results represent a local repeated-query benchmark, not production throughput.

## Reliability verification

- Unit tests passed.
- Live cache MISS followed by HIT.
- Citation-preserving response caching.
- Positive TTL verified.
- Redis outage handled with HTTP 200 and cache BYPASS.
- Automatic cache recovery after Redis restart.

## v1.1.0 - Reliability Upgrade

- Cache eligibility requires successful upstream numeric grounding and no answer rejection.
- Corrupt JSON entries are recoverable through successful upstream refresh.
- Process-local per-key synchronization prevents redundant concurrent cache fills.
- Ten concurrent identical cacheable requests required one upstream execution in a controlled regression test.
- 17 passing automated tests, up from 11.

Synchronization is process-local, not distributed.
The original 496x benchmark describes identical repeated requests on the earlier release, not general workload acceleration.
Use Financial RAG Engine v2.2.0 for the updated cache validation contract.

## v2.3.0 - Correctness improvements

- Metric and fiscal-year-aware numerical grounding.
- Deterministic values checked against reconstructed evidence.
- Improved financial context, rounding and date handling.
- Expanded natural-language metric routing.
- Balanced evidence allocation across company-year pairs.
- Improved citation and rejection reporting.
- Missing-index handling for integration tests.
- 220 tests passed with the local index available.

### Limitations

Numerical grounding is not comprehensive semantic verification.
Complex claims, company attribution and growth calculations
require further validation. Internal retrieval benchmarks do
not establish general accuracy. Production authentication
and automated dataset acquisition remain outside this release.

## v1.2.0 - Repeatable benchmark

The benchmark requires the active RAG_CACHE_VERSION and
matching REDIS_URL. Only the exact benchmark cache entry
is deleted before timing. Use an isolated local gateway.

Historical latency measurements apply to the original
pipeline, not the updated deterministic RAG implementation.

17 gateway tests passed.
