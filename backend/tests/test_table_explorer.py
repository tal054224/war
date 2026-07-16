"""
Seam 1 — Generic read-only, tick-scoped table reader (issue #7).

Completes the transparency promise: the raw DB explorer (and the orders / intel
god-mode panels) read any whitelisted table, scoped to the current scrub tick so
raw rows line up with the moment being investigated. Transparency is read-only.

Tests drive the reader with the fake-session-factory pattern and assert *what is
returned* and *that the query is tick-scoped / safe*, not how a phase runs.
"""

import pytest

from core.table_explorer import read_table_rows, is_readable_table

from .conftest import FakeResult, make_session_factory


def _recording_factory(rows):
    """A session factory that returns `rows` and records every executed query."""
    from contextlib import asynccontextmanager

    executed: list[tuple[str, dict]] = []

    class RecordingSession:
        async def execute(self, stmt, params=None):
            executed.append((str(stmt), params or {}))
            return FakeResult(rows)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield RecordingSession()

    return factory, executed


async def test_reads_rows_from_a_whitelisted_table():
    rows = [
        {"order_id": 1, "unit_id": "u1", "action_type": "move", "ticks_remaining": 2},
        {"order_id": 2, "unit_id": "u2", "action_type": "attack", "ticks_remaining": 1},
    ]
    factory, _ = _recording_factory(rows)
    result = await read_table_rows(factory, "active_orders")
    assert result == rows


async def test_strips_embedding_column_from_memory_rows():
    rows = [{"memory_id": 1, "description": "enemy east", "embedding": [0.1] * 768}]
    factory, _ = _recording_factory(rows)
    result = await read_table_rows(factory, "agent_memories")
    assert result == [{"memory_id": 1, "description": "enemy east"}]


async def test_rejects_a_non_whitelisted_table():
    factory, _ = _recording_factory([])
    with pytest.raises(ValueError):
        await read_table_rows(factory, "pg_shadow")
    assert is_readable_table("pg_shadow") is False
    assert is_readable_table("active_orders") is True


async def test_scopes_query_to_tick_via_the_tables_tick_column():
    factory, executed = _recording_factory([])
    await read_table_rows(factory, "intelligence_reports", tick=4)
    sql, params = executed[0]
    assert "tick_published <= :tick" in sql
    assert params["tick"] == 4


async def test_ignores_tick_for_tables_without_a_tick_column():
    factory, executed = _recording_factory([])
    await read_table_rows(factory, "units", tick=4)
    sql, params = executed[0]
    assert "WHERE" not in sql.upper()
    assert "tick" not in params
