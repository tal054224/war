"""
Generic read-only, tick-scoped table reader for god-mode DB transparency (#7).

The raw DB explorer and the orders/intel god-mode panels are pure readers over
this one deep function: given a table and a scrub tick, return that table's rows
*as of* the tick. It is deliberately read-only (no writes) and only exposes a
whitelist of tables, so "browse any table" can never become "read anything" or
"edit rows".
"""

from sqlalchemy import text as sql_text

# Whitelist of readable tables mapped to the column that scopes them to a tick
# ("as of tick N" == rows whose tick column is <= N). None means the table has no
# meaningful tick dimension, so a requested tick is ignored and all rows return.
READABLE_TABLES: dict[str, str | None] = {
    "factions": None,
    "sectors": None,
    "sector_connections": None,
    "units": None,
    "agents": None,
    "game_state": None,
    "active_orders": "tick_issued",
    "agent_memories": "tick_created",
    "intelligence_reports": "tick_published",
    "tick_log": "tick",
    "tick_snapshots": "tick",
    "agent_reasoning": "tick",
    "agent_interviews": "tick",
    "diplomacy_transcripts": "tick",
}

# Columns never returned by the raw explorer: the memory embedding is a 768-dim
# vector — huge and not useful as raw text.
_EXCLUDED_COLUMNS = {"embedding"}

DEFAULT_LIMIT = 500


def is_readable_table(table: str) -> bool:
    """Whether `table` may be read by the raw explorer."""
    return table in READABLE_TABLES


async def read_table_rows(session_factory, table: str, tick: int | None = None,
                          limit: int = DEFAULT_LIMIT) -> list[dict]:
    """
    Return the rows of `table`, scoped to `tick` when the table has a tick
    column. Raises ValueError for any non-whitelisted table (read-only, safe).
    """
    if table not in READABLE_TABLES:
        raise ValueError(f"Table {table!r} is not readable")

    tick_column = READABLE_TABLES[table]
    where = ""
    params: dict = {"limit": limit}
    if tick is not None and tick_column is not None:
        where = f"WHERE {tick_column} <= :tick"
        params["tick"] = tick

    async with session_factory() as session:
        result = await session.execute(
            sql_text(f"SELECT * FROM {table} {where} LIMIT :limit"),
            params,
        )
        rows = result.mappings().all()

    return [
        {k: v for k, v in dict(r).items() if k not in _EXCLUDED_COLUMNS}
        for r in rows
    ]
