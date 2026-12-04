"""Run with gateway and RAG running. Uses a fresh question per invocation."""
import json
import statistics
import time
import httpx


def main():
    payload = {'question': 'What was Apple FY2024 revenue in USD millions?', 'tickers': ['AAPL'], 'years': [2024]}
    with httpx.Client(base_url='http://127.0.0.1:8001', timeout=130, trust_env=False) as client:
        before = client.get('/stats').json()
        t = time.perf_counter()
        first = client.post('/query', json=payload)
        cold = (time.perf_counter() - t) * 1000
        first.raise_for_status()
        assert first.headers.get('X-Cache') == 'MISS', first.headers
        warm = []
        for _ in range(20):
            t = time.perf_counter()
            response = client.post('/query', json=payload)
            warm.append((time.perf_counter() - t) * 1000)
            response.raise_for_status()
            assert response.headers.get('X-Cache') == 'HIT', 'Response not cached; check citations and Redis'
            assert response.json() == first.json(), 'Cached response changed'
        after = client.get('/stats').json()
        median = statistics.median(warm)
        result = {'cold_single_ms': round(cold, 2), 'warm_n': len(warm), 'warm_median_ms': round(median, 2), 'warm_p95_nearest_rank_ms': round(sorted(warm)[18], 2), 'cold_to_warm_median_ratio': round(cold / median, 2), 'upstream_requests_delta': after['upstream_requests'] - before['upstream_requests'], 'hits_delta': after['hits'] - before['hits'], 'answer': first.json()['answer']}
        print(json.dumps(result, indent=2))
        assert result['upstream_requests_delta'] == 1 and result['hits_delta'] == 20

if __name__ == '__main__':
    main()
