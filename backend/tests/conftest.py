"""
Shared test fixtures.

The fake_session_factory fixture lets tests control DB query results without
a real database. Each test configures `rows_by_query` to return specific rows
for specific SQL keywords — good enough for the narrow queries in the tools.
"""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import networkx as nx
import pytest


class FakeResult:
    """Mimics SQLAlchemy MappingResult."""

    def __init__(self, rows: list[dict]):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return [dict(r) for r in self._rows]

    def first(self):
        return dict(self._rows[0]) if self._rows else None

    def scalar_one_or_none(self):
        if not self._rows:
            return None
        row = self._rows[0]
        return next(iter(row.values()))

    def scalar_one(self):
        row = self._rows[0]
        return next(iter(row.values()))


class FakeSession:
    """
    Fake async SQLAlchemy session.

    Configure `rows_by_keyword` to map a SQL keyword (case-insensitive substring
    of the query) to the list of dicts that query should return.

    e.g. {"FROM units": [{"unit_id": "u1", ...}]}
    """

    def __init__(self, rows_by_keyword: dict[str, list[dict]]):
        self._rows = rows_by_keyword
        self._executed = []

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self._executed.append(sql)
        for keyword, rows in self._rows.items():
            if keyword.upper() in sql.upper():
                return FakeResult(rows)
        return FakeResult([])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    def begin(self):
        return self  # begin() is used as async context manager too

    async def commit(self):
        pass


def make_session_factory(rows_by_keyword: dict[str, list[dict]]):
    """Return an async context-manager factory that yields a FakeSession."""

    @asynccontextmanager
    async def factory():
        yield FakeSession(rows_by_keyword)

    return factory


@pytest.fixture
def blue_sector_graph() -> nx.Graph:
    """
    Minimal 3-sector graph:
      home (1,1) ─── east_neighbor (2,1, travel=2)
      home (1,1) ─── south_neighbor (1,2, travel=1)
    """
    G = nx.Graph()
    G.add_node("home", name="Home Base", terrain_type="urban", pos_x=1, pos_y=1, strategic_value=5)
    G.add_node("east_sector", name="East Field", terrain_type="plain", pos_x=2, pos_y=1, strategic_value=3)
    G.add_node("south_sector", name="South Hills", terrain_type="forest", pos_x=1, pos_y=2, strategic_value=4)
    G.add_edge("home", "east_sector", travel_time_ticks=2)
    G.add_edge("home", "south_sector", travel_time_ticks=1)
    return G
