"""Measure one deterministic question on an isolated, loopback gateway."""
import argparse
import json
import math
import os
import statistics
import time

import httpx
import redis

from gateway import Query, cache_key


def positive_int(value):
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("sample count must be positive")
    return count


def request(client, payload, expected_status):
    start = time.perf_counter()
    response = client.post("/query", json=payload)
    milliseconds = (time.perf_counter() - start) * 1000
    response.raise_for_status()
    assert response.headers.get("X-Cache") == expected_status, response.headers
    return response.json(), milliseconds


def benchmark(url, miss_count, hit_count):
    payload = {
        "question": "What was Apple FY2024 revenue in USD millions?",
        "tickers": ["AAPL"],
        "years": [2024],
    }
    version = os.environ.get("RAG_CACHE_VERSION", "")
    if not version.strip():
        raise RuntimeError("Set the running gateway's RAG_CACHE_VERSION first.")
    key = cache_key(Query(**payload), version)
    miss_times = []
    hit_times = []
    reference = None

    with (
        redis.Redis.from_url(
            os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
            socket_connect_timeout=2,
            socket_timeout=2,
        ) as cache,
        httpx.Client(base_url=url, timeout=130, trust_env=False) as client,
    ):
        before = client.get("/stats").json()
        for _ in range(miss_count):
            cache.delete(key)
            answer, elapsed = request(client, payload, "MISS")
            if reference is None:
                reference = answer
            assert answer == reference, "Upstream response changed"
            miss_times.append(elapsed)
        for _ in range(hit_count):
            answer, elapsed = request(client, payload, "HIT")
            assert answer == reference, "Cached response changed"
            hit_times.append(elapsed)
        after = client.get("/stats").json()

    assert after["upstream_requests"] - before["upstream_requests"] == miss_count
    assert after["stores"] - before["stores"] == miss_count
    assert after["hits"] - before["hits"] == hit_count

    return {
        "miss_n": miss_count,
        "hit_n": hit_count,
        "miss_median_ms": round(statistics.median(miss_times), 2),
        "hit_median_ms": round(statistics.median(hit_times), 2),
        "hit_p95_nearest_rank_ms": (
            round(sorted(hit_times)[math.ceil(0.95 * hit_count) - 1], 2)
            if hit_count >= 20 else None
        ),
        "upstream_requests_delta": miss_count,
        "hits_delta": hit_count,
        "identical_payloads": True,
        "miss_samples_ms": [round(value, 2) for value in miss_times],
        "hit_samples_ms": [round(value, 2) for value in hit_times],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-url", default="http://127.0.0.1:8001")
    parser.add_argument("--miss-samples", type=positive_int, default=1)
    parser.add_argument("--hit-samples", type=positive_int, default=20)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.gateway_url, args.miss_samples, args.hit_samples), indent=2))
