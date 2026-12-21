import sqlite3
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import TicketInput
from app.providers import BedrockProvider, DemoProvider
from app.store import Store

TICKET = {"subject": "Duplicate invoice charge", "description": "My subscription was charged twice this month."}


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "tickets.db"), retry_delay=0, _env_file=None)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


def test_submit_process_and_restart(client, settings):
    row = client.post('/tickets', json=TICKET).json()
    assert row['status'] == 'queued'
    assert Store(settings.db_path).get(row['id'])['description'] == TICKET['description']
    result = client.post(f"/tickets/{row['id']}/process").json()
    assert result['status'] == 'completed'
    assert result['result']['category'] == 'billing'
    assert client.post(f"/tickets/{row['id']}/process").json()['attempts'] == 1
    restarted = TestClient(create_app(settings))
    assert restarted.get(f"/tickets/{row['id']}").json()['result'] == result['result']


# Five distinct provider/validation failures × three retry positions = 15 injected cases.
@pytest.mark.parametrize('failure', ['timeout', 'api', 'missing', 'category', 'empty_steps'])
@pytest.mark.parametrize('failures_before_success', [1, 2, 3])
def test_injected_failures_preserve_ticket(settings, failure, failures_before_success):
    valid = DemoProvider().classify(TicketInput(**TICKET))
    bad = {'timeout': TimeoutError('network'), 'api': RuntimeError('provider unavailable'),
           'missing': {}, 'category': {**valid, 'category': 'invalid'},
           'empty_steps': {**valid, 'suggested_steps': ['']}}[failure]
    provider = Mock()
    provider.classify.side_effect = [bad] * failures_before_success + [valid]
    client = TestClient(create_app(settings, provider))
    row = client.post('/tickets', json=TICKET).json()
    result = client.post(f"/tickets/{row['id']}/process").json()
    assert result['status'] == ('failed' if failures_before_success == 3 else 'completed')
    assert result['attempts'] == min(failures_before_success + 1, 3)
    persisted = Store(settings.db_path).get(row['id'])
    assert persisted['subject'] == TICKET['subject']
    assert persisted['description'] == TICKET['description']
    if failures_before_success == 3:
        assert persisted['error']
        assert client.post(f"/tickets/{row['id']}/process").json()['status'] == 'completed'


def test_validation_auth_and_not_found(settings):
    settings.api_key = 'test-secret'
    client = TestClient(create_app(settings))
    assert client.get('/tickets').status_code == 401
    assert client.post('/tickets', json=TICKET).status_code == 401
    headers = {'X-API-Key': 'test-secret'}
    assert client.post('/tickets', json={'subject': ' '}, headers=headers).status_code == 422
    assert client.get('/tickets', headers=headers).json() == []
    assert client.get('/tickets/missing', headers=headers).status_code == 404
    assert client.post('/tickets/missing/process', headers=headers).status_code == 404


def test_leases_and_interrupted_processing(settings):
    store = Store(settings.db_path)
    row = store.submit(TicketInput(**TICKET))
    token = store.claim(row['id'], 'demo')
    assert token
    assert Store(settings.db_path).claim(row['id'], 'demo') is None
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute('UPDATE tickets SET lease_until=0 WHERE id=?', (row['id'],))
    new_token = store.claim(row['id'], 'demo')
    assert new_token and new_token != token
    store.finish(row['id'], token, error='stale worker')
    assert store.get(row['id'])['status'] == 'processing'
    store.finish(row['id'], new_token, error='retryable')
    assert store.get(row['id'])['status'] == 'failed'


def test_bedrock_adapter_contract():
    expected = DemoProvider().classify(TicketInput(**TICKET))
    client = Mock()
    client.converse.return_value = {'output': {'message': {'content': [
        {'toolUse': {'name': 'record_triage', 'input': expected}}]}}}
    provider = BedrockProvider('test-model', 'us-east-1', client)
    assert provider.classify(TicketInput(**TICKET)) == expected
    request = client.converse.call_args.kwargs
    assert request['toolConfig']['tools'][0]['toolSpec']['inputSchema']['json']['additionalProperties'] is False
    assert request['modelId'] == 'test-model'
    client.converse.return_value = {'output': {'message': {'content': [{'text': 'not structured'}]}}}
    with pytest.raises(ValueError):
        provider.classify(TicketInput(**TICKET))


def test_dashboard_and_pagination(client):
    assert 'DEMO MODE' in client.get('/').text
    assert client.get('/health').json()['provider'] == 'demo'
    for _ in range(3):
        client.post('/tickets', json=TICKET)
    assert len(client.get('/tickets?limit=2').json()) == 2
    assert len(client.get('/tickets?limit=2&offset=2').json()) == 1
    assert client.get('/tickets?limit=101').status_code == 422


def test_lambda_http_api_adapter(settings):
    import asyncio

    from mangum import Mangum

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        handler = Mangum(create_app(settings), lifespan='off')
        event = {
            'version': '2.0', 'routeKey': 'GET /health', 'rawPath': '/health',
            'rawQueryString': '', 'headers': {'host': 'example.execute-api.amazonaws.com'},
            'requestContext': {'http': {'method': 'GET', 'path': '/health',
                                       'sourceIp': '127.0.0.1', 'protocol': 'HTTP/1.1'}},
            'isBase64Encoded': False,
        }
        response = handler(event, {})
        assert response['statusCode'] == 200
        assert 'demo' in response['body']
    finally:
        loop.close()
        asyncio.set_event_loop(None)
