import asyncio
from types import SimpleNamespace

import pytest

from app.main import DatabaseSchemaNotReady, check_broker_ready, expected_alembic_heads, validate_alembic_heads


class FakeRedisClient:
    def __init__(self) -> None:
        self.closed = False

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        self.closed = True


class FailingRedisClient(FakeRedisClient):
    async def ping(self) -> bool:
        raise ConnectionError("broker unavailable")


def test_broker_readiness_pings_configured_redis_url(monkeypatch) -> None:
    calls = {}
    client = FakeRedisClient()

    class FakeRedis:
        @staticmethod
        def from_url(url: str, **kwargs):
            calls["url"] = url
            calls["kwargs"] = kwargs
            return client

    monkeypatch.setattr("app.main.Redis", FakeRedis)

    asyncio.run(check_broker_ready(SimpleNamespace(redis_url="redis://broker:6379/5")))

    assert calls["url"] == "redis://broker:6379/5"
    assert calls["kwargs"]["socket_connect_timeout"] == 2
    assert calls["kwargs"]["socket_timeout"] == 2
    assert client.closed is True


def test_broker_readiness_closes_client_on_failure(monkeypatch) -> None:
    client = FailingRedisClient()

    class FakeRedis:
        @staticmethod
        def from_url(url: str, **kwargs):
            del url, kwargs
            return client

    monkeypatch.setattr("app.main.Redis", FakeRedis)

    try:
        asyncio.run(check_broker_ready(SimpleNamespace(redis_url="redis://broker:6379/0")))
    except ConnectionError:
        pass

    assert client.closed is True


def test_expected_alembic_heads_uses_packaged_migrations() -> None:
    assert expected_alembic_heads() == frozenset({"0007_timescale_policies"})


def test_schema_readiness_requires_database_at_code_head() -> None:
    validate_alembic_heads({"0007_timescale_policies"}, frozenset({"0007_timescale_policies"}))

    with pytest.raises(DatabaseSchemaNotReady):
        validate_alembic_heads({"0006_agent_plans"}, frozenset({"0007_timescale_policies"}))
