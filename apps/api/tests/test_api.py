import pytest
from fastapi.testclient import TestClient
from app import main

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'DB', str(tmp_path / 'test.db'))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    return TestClient(main.app)

def test_empty_and_missing_provider(client):
    assert client.get('/api/v1/dashboard').json()['network'] is None
    client.post('/api/v1/networks/demo')
    assert client.get('/api/v1/forecasts').status_code == 503
    assert client.get('/api/v1/forecasts?horizon=17').status_code == 422

def test_deterministic_run_and_review(client):
    network = client.post('/api/v1/networks/demo').json()['network']
    assert len(network['stops']) == 60
    for template in ['demand_surge', 'road_closure', 'fleet_shortage']:
        sid = client.post('/api/v1/scenarios', json={'template': template, 'n_seeds': 2}).json()['id']
        first = client.post(f'/api/v1/scenarios/{sid}/run').json()
        second = client.post(f'/api/v1/scenarios/{sid}/run').json()
        assert first['strategies'] == second['strategies']
        for strategy in first['strategies']:
            assert sum(strategy['allocation']) <= (20 if template == 'fleet_shortage' else 24)
            assert strategy['lower'] <= strategy['mean_wait'] <= strategy['upper']
        reviewed = client.post(f'/api/v1/recommendations/{sid}/review', json={'status':'accepted', 'note':'Reviewed'}).json()
        assert reviewed['review']['status'] == 'accepted'

def test_invalid_groq_response(client, monkeypatch):
    class Invalid:
        async def generate(self, *args):
            return {'items': [{'route_id':'bad', 'value':-1, 'lower':0, 'upper':1}]}
    client.post('/api/v1/networks/demo')
    monkeypatch.setattr(main, 'get_provider', lambda: Invalid())
    assert client.get('/api/v1/forecasts').status_code == 502

def test_valid_groq_contract(client, monkeypatch):
    class Valid:
        async def generate(self, *args):
            return {'items':[{'route_id':f'r{i}', 'value':50, 'lower':30, 'upper':70} for i in range(6)]}
    client.post('/api/v1/networks/demo')
    monkeypatch.setattr(main, 'get_provider', lambda: Valid())
    result = client.get('/api/v1/forecasts').json()
    assert len(result['items']) == 6
    assert all(x['provenance']['source_type'] == 'synthetic' for x in result['items'])
    assert 'unvalidated' in result['warning'].lower() or 'no trained' in result['warning'].lower()

def test_invalid_scenario_and_review(client):
    assert client.post('/api/v1/scenarios', json={'template':'other'}).status_code == 422
    assert client.post('/api/v1/scenarios', json={'template':'road_closure','n_seeds':1000}).status_code == 422
    assert client.post('/api/v1/recommendations/missing/review', json={'status':'accepted'}).status_code == 404
