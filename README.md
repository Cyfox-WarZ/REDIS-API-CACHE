🚀 **[Open the live Streamlit demo](https://financial-rag-engine-u8pxfc6k7dcqjjshxkjgwp.streamlit.app/)**

# Redis API Cache

Local FastAPI cache-aside gateway for the [Financial RAG Engine](https://github.com/Cyfox-WarZ/FINANCIAL-RAG-ENGINE/tree/streamlit-deployment). `POST /query` returns the original structured response and `X-Cache: HIT`, `MISS` or `BYPASS`. `GET /metadata` proxies the upstream; `/stats` exposes process-local counters; `/health` reports gateway liveness and Redis reachability, not upstream readiness.

## Run (Windows PowerShell)

Prerequisites: Python with the dependencies in `requirements.txt` (verified on Python 3.14), WSL Redis listening on localhost:6379, and RAG API running at localhost:8000 with its existing index and credentials.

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

Keys hash the exact trimmed question and normalized, order-preserving scope, with a versioned namespace. The whole response is cached, including source evidence and positional citations. Only nonempty cited results with valid citation IDs and no missing pairs are eligible; this is not semantic verification or a guaranteed refusal detector. No transient errors are cached. Redis read errors bypass caching; write errors do not block the answer. TTL expires old entries. Stats reset on process restart. Concurrent identical cache fills are coalesced within one gateway process. The gateway is intended for loopback use. It has no rate limiting, authentication, or distributed locking. `MISS` reports that the lookup had no usable value. Successful storage is tracked separately.

## Verification and performance

The 2026-12-11 verification used standalone FastAPI and Redis 8.0.5 in WSL on Windows. Redis ran on loopback with a fresh namespace and a four-second TTL. The live check verified identical direct-API, gateway, and [Financial MCP Server](https://github.com/Cyfox-WarZ/FINANCIAL-MCP-SERVER) payloads for Apple FY2024 revenue, cache expiry, HTTP 503 for unavailable upstream, HTTP 200 with `BYPASS` during Redis outage, and recovery to `MISS` then `HIT`. The unit suite uses fake Redis and mocked HTTP. All 17 tests passed with one Starlette deprecation warning.

The API was warmed once before timing. The benchmark cleared only the selected query key before each miss and sent the same query for every hit. Timing covers a local HTTP round trip, Redis I/O, and the already initialized deterministic upstream on misses. It excludes model startup and remote generation.

| Measurement | Samples | Result |
|---|---:|---:|
| MISS median | 12 | 9.11 ms |
| HIT median | 40 | 3.70 ms |
| HIT p95, nearest rank | 40 | 4.17 ms |
| Upstream executions | 52 requests | 12 |
| Identical payloads | 52 requests | 52 |

Run the same workload against an isolated gateway with the same `REDIS_URL` and `RAG_CACHE_VERSION` as the server. Warm the RAG API before timing and use a TTL longer than the hit loop.

```powershell
.\.venv\Scripts\python.exe benchmark.py --miss-samples 12 --hit-samples 40
```

[Raw benchmark samples](benchmark_results_2026-12-11.json)

The statement-reconstruction follow-up used another isolated Redis 8.0.5
namespace with RAG revision `5b4addb`. Microsoft's FY2024 operating cash
flow and total assets matched the direct API amounts, fiscal year,
citations, and reconstruction verdict. Each query produced a MISS
followed by a HIT with byte-identical response bodies. All 17 gateway
tests passed again with one Starlette deprecation warning.
The repeated Apple workload ran alongside other checks and measured a
14.97 ms median across 12 misses and a 5.86 ms median across 40 hits.
[RAG review results](https://github.com/Cyfox-WarZ/FINANCIAL-RAG-ENGINE/pull/1)

### Historical single-miss benchmark

The original pipeline recorded a 4027.8 ms first miss, an 8.12 ms median and 10.33 ms p95 over 20 identical hits, and one upstream execution across 21 requests. The measured single-miss to hit-median ratio was 496.06× under those conditions.

## v1.1.0 - Reliability Upgrade

- Cache eligibility requires successful upstream numeric grounding and no answer rejection.
- Corrupt JSON entries are recoverable through successful upstream refresh.
- Process-local per-key synchronization prevents redundant concurrent cache fills.
- Ten concurrent identical cacheable requests required one upstream execution in a controlled regression test.
- 17 passing automated tests, up from 11.

Synchronization is process-local, not distributed.
The original 496x benchmark describes identical repeated requests on the earlier release, not general workload acceleration.
Use Financial RAG Engine v2.2.0 for the updated cache validation contract.

## v1.2.0 - Repeatable benchmark

The benchmark requires the active RAG_CACHE_VERSION and
matching REDIS_URL. Only the exact benchmark cache entry
is deleted before timing. Use an isolated local gateway.

Historical latency measurements apply to the original
pipeline, not the updated deterministic RAG implementation.

17 gateway tests passed.
