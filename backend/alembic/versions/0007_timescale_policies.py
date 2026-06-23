"""Add Timescale retention and compression policies.

Revision ID: 0007_timescale_policies
Revises: 0006_agent_plans
Create Date: 2026-06-23
"""

import os

from alembic import op

revision = "0007_timescale_policies"
down_revision = "0006_agent_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    metric_retention_days = _positive_int_env("TIMESCALE_METRIC_RETENTION_DAYS", 90)
    event_retention_days = _positive_int_env("TIMESCALE_EVENT_RETENTION_DAYS", 180)
    compression_after_days = _positive_int_env("TIMESCALE_COMPRESS_AFTER_DAYS", 7)
    chunk_interval_days = _positive_int_env("TIMESCALE_CHUNK_INTERVAL_DAYS", 1)

    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    op.execute(_set_chunk_interval_sql("metric_samples", "observed_at", chunk_interval_days))
    op.execute(_set_chunk_interval_sql("event_logs", "created_at", chunk_interval_days))
    op.execute(
        """
        ALTER TABLE metric_samples SET (
          timescaledb.compress,
          timescaledb.compress_segmentby = 'tenant_id,endpoint_id,metric_name',
          timescaledb.compress_orderby = 'observed_at DESC'
        )
        """
    )
    op.execute(
        """
        ALTER TABLE event_logs SET (
          timescaledb.compress,
          timescaledb.compress_segmentby = 'tenant_id,endpoint_id,event_type',
          timescaledb.compress_orderby = 'created_at DESC'
        )
        """
    )
    op.execute(_compression_policy_sql("metric_samples", compression_after_days))
    op.execute(_compression_policy_sql("event_logs", compression_after_days))
    op.execute(_retention_policy_sql("metric_samples", metric_retention_days))
    op.execute(_retention_policy_sql("event_logs", event_retention_days))


def downgrade() -> None:
    op.execute("SELECT remove_retention_policy('metric_samples', if_exists => TRUE)")
    op.execute("SELECT remove_retention_policy('event_logs', if_exists => TRUE)")
    op.execute("SELECT remove_compression_policy('metric_samples', if_exists => TRUE)")
    op.execute("SELECT remove_compression_policy('event_logs', if_exists => TRUE)")
    op.execute("ALTER TABLE metric_samples SET (timescaledb.compress = false)")
    op.execute("ALTER TABLE event_logs SET (timescaledb.compress = false)")


def _positive_int_env(name: str, default: int) -> int:
    value = os.environ.get(name, str(default))
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if parsed < 1:
        raise ValueError(f"{name} must be at least 1")
    return parsed


def _set_chunk_interval_sql(table: str, time_column: str, days: int) -> str:
    return (
        f"SELECT set_chunk_time_interval('{table}', INTERVAL '{days} days', "
        f"dimension_name => '{time_column}')"
    )


def _compression_policy_sql(table: str, days: int) -> str:
    return f"SELECT add_compression_policy('{table}', INTERVAL '{days} days', if_not_exists => TRUE)"


def _retention_policy_sql(table: str, days: int) -> str:
    return f"SELECT add_retention_policy('{table}', INTERVAL '{days} days', if_not_exists => TRUE)"
