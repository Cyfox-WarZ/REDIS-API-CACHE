import time
import httpx
import pytest
from fastapi.testclient import TestClient
from gateway import Gateway, Query, cache_key, create_app

class FakeRedis:
    def __init__(self): self.data = {}; self.down = False; self.write_down = False
    def get(self, key):
        if self.down: raise ConnectionError()
        value, deadline = self.data.get(key, (None, 0))
        return value if time.monotonic() < deadline else None
    def set(self, key, value, ex):
        if self.down or self.write_down: raise ConnectionError()
        self.data[key] = (value, time.monotonic() + ex)
    def ping(self): return not self.down

PAYLOAD = {'question': 'Revenue?', 'tickers': ['AAPL'], 'years': [2024]}

def answer(payload):
    return {'question': payload['question'], 'answer': '391035 [S1]', 'sources': [{'page': 1}], 'source_count': 1, 'missing': [], 'detected_metrics': ['revenue'], 'citation_report': {'has_citations': True, 'all_citations_valid': True, 'numeric_grounding_passed': True, 'answer_rejected': False}}

@pytest.fixture
def setup():
    import json
    cache = FakeRedis(); state = {'calls': 0, 'status': 200, 'valid': True, 'timeout': False, 'malformed': False}
    def handler(request):
        if request.url.path == '/metadata': return httpx.Response(200, json={'companies': {'AAPL':'Apple'}, 'available_pairs': [{'ticker':'AAPL','fiscal_year':2024}]})
        state['calls'] += 1
        if state['timeout']: raise httpx.ReadTimeout('test')
        if state['status'] != 200: return httpx.Response(state['status'], json={'detail': 'test'})
        result = answer(json.loads(request.content))
        if not state['valid']: result['citation_report']['has_citations'] = False
        if state['malformed']: result.pop('sources')
        return httpx.Response(200, json=result)
    with httpx.Client(base_url='http://test', transport=httpx.MockTransport(handler)) as upstream:
        gateway = Gateway(cache, upstream, 'release1', ttl=60)
        with TestClient(create_app(gateway)) as client:
            yield client, cache, state, gateway

def test_miss_hit_and_stats(setup):
    c, _, s, _ = setup
    a = c.post('/query', json=PAYLOAD); b = c.post('/query', json=PAYLOAD)
    assert a.headers['X-Cache'] == 'MISS' and b.headers['X-Cache'] == 'HIT'
    assert a.json() == b.json() and s['calls'] == 1
    assert c.get('/stats').json()['hit_rate'] == .5

def test_expiry(setup):
    c, cache, s, _ = setup
    c.post('/query', json=PAYLOAD)
    for key, (value, _) in list(cache.data.items()): cache.data[key] = (value, 0)
    assert c.post('/query', json=PAYLOAD).headers['X-Cache'] == 'MISS'
    assert s['calls'] == 2

def test_key_scope_order_and_version():
    a = Query(**PAYLOAD); b = Query(**{**PAYLOAD,'years':[2025]})
    assert cache_key(a,'v1') != cache_key(b,'v1') != cache_key(b,'v2')
    assert cache_key(a,'v1') != cache_key(a,'v2')
    x = Query(**{**PAYLOAD,'tickers':['AAPL','NVDA']}); y = Query(**{**PAYLOAD,'tickers':['NVDA','AAPL']})
    assert cache_key(x,'v1') != cache_key(y,'v1')
    assert cache_key(a,'v1') == cache_key(Query(**{**PAYLOAD,'tickers':[' aapl ','AAPL']}),'v1')

def test_redis_outage(setup):
    c, cache, s, _ = setup; cache.down = True
    r = c.post('/query', json=PAYLOAD)
    assert r.status_code == 200 and r.headers['X-Cache'] == 'BYPASS' and s['calls'] == 1
    assert c.get('/health').json()['redis'] == 'down'

def test_write_failure(setup):
    c, cache, _, _ = setup; cache.write_down = True
    assert c.post('/query', json=PAYLOAD).status_code == 200
    assert c.get('/stats').json()['redis_errors'] == 1

def test_errors_not_cached(setup):
    c, cache, s, _ = setup; s['status'] = 503
    assert c.post('/query', json=PAYLOAD).status_code == 502 and not cache.data
    s['status'] = 200
    assert c.post('/query', json=PAYLOAD).headers['X-Cache'] == 'MISS'

def test_uncited_not_cached(setup):
    c, cache, s, _ = setup; s['valid'] = False
    assert c.post('/query', json=PAYLOAD).status_code == 200 and not cache.data
    assert c.post('/query', json=PAYLOAD).headers['X-Cache'] == 'MISS'

def test_timeout(setup):
    c, cache, s, _ = setup; s['timeout'] = True
    assert c.post('/query', json=PAYLOAD).status_code == 504 and not cache.data

def test_malformed_upstream(setup):
    c, cache, s, _ = setup; s['malformed'] = True
    assert c.post('/query', json=PAYLOAD).status_code == 502 and not cache.data

def test_invalid_request_and_metadata(setup):
    c, _, s, _ = setup
    assert c.post('/query', json={**PAYLOAD,'question':' '}).status_code == 422 and s['calls'] == 0
    assert c.get('/metadata').json()['companies'] == {'AAPL':'Apple'}

def test_corrupt_cache(setup):
    c, cache, _, g = setup
    cache.set(cache_key(Query(**PAYLOAD),g.version),'not-json',ex=60)
    assert c.post('/query', json=PAYLOAD).status_code == 200

@pytest.mark.parametrize("field,value", [
    ("numeric_grounding_passed", False),
    ("answer_rejected", True),
    ("numeric_grounding_passed", None),
    ("answer_rejected", None),
])
def test_unverified_not_cacheable(field, value):
    from gateway import cacheable

    result = answer(PAYLOAD)
    result["citation_report"][field] = value

    assert not cacheable(result)


def test_corrupt_entry_recovers(setup):
    c, cache, state, g = setup

    key = cache_key(Query(**PAYLOAD), g.version)
    cache.set(key, "invalid-json", ex=60)

    assert c.post(
        "/query", json=PAYLOAD
    ).headers["X-Cache"] == "MISS"

    assert c.post(
        "/query", json=PAYLOAD
    ).headers["X-Cache"] == "HIT"

    assert state["calls"] == 1
    assert g.stats()["corrupt_entries"] == 1


def test_concurrent_identical_requests():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    import json

    cache = FakeRedis()
    calls = []
    barrier = Barrier(10)

    def handler(request):
        calls.append(1)
        time.sleep(0.1)
        return httpx.Response(
            200, json=answer(json.loads(request.content))
        )

    with httpx.Client(
        base_url="http://test",
        transport=httpx.MockTransport(handler)
    ) as upstream:

        g = Gateway(cache, upstream, "concurrency-test")

        def worker(_):
            barrier.wait(timeout=5)
            return g.query(Query(**PAYLOAD))[1]

        with ThreadPoolExecutor(max_workers=10) as pool:
            statuses = list(pool.map(worker, range(10)))

        assert len(calls) == 1
        assert statuses.count("MISS") == 1
        assert statuses.count("HIT") == 9
        assert not g.key_locks
