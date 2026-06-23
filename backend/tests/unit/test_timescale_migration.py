import importlib.util
from pathlib import Path

import pytest

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2] / "alembic" / "versions" / "0007_timescale_policies.py"
)
spec = importlib.util.spec_from_file_location("timescale_policy_migration", MIGRATION_PATH)
assert spec and spec.loader
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class FakeOp:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, statement: str) -> None:
        self.statements.append(statement)


def test_timescale_policy_migration_uses_configured_retention(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_op = FakeOp()
    monkeypatch.setattr(migration, "op", fake_op)
    monkeypatch.setenv("TIMESCALE_METRIC_RETENTION_DAYS", "30")
    monkeypatch.setenv("TIMESCALE_EVENT_RETENTION_DAYS", "45")
    monkeypatch.setenv("TIMESCALE_COMPRESS_AFTER_DAYS", "3")
    monkeypatch.setenv("TIMESCALE_CHUNK_INTERVAL_DAYS", "2")

    migration.upgrade()
    sql = "\n".join(fake_op.statements)

    assert "set_chunk_time_interval('metric_samples', INTERVAL '2 days'" in sql
    assert "add_compression_policy('metric_samples', INTERVAL '3 days'" in sql
    assert "add_retention_policy('metric_samples', INTERVAL '30 days'" in sql
    assert "add_retention_policy('event_logs', INTERVAL '45 days'" in sql
    assert "timescaledb.compress_segmentby = 'tenant_id,endpoint_id,metric_name'" in sql


def test_timescale_policy_migration_rejects_invalid_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIMESCALE_METRIC_RETENTION_DAYS", "0")

    with pytest.raises(ValueError, match="at least 1"):
        migration.upgrade()
