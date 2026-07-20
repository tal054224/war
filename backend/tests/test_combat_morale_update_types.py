"""
Regression guard for the combat morale-update query.

Bug: under asyncpg, bind parameters inside a `CASE WHEN ... THEN :la ELSE :lb`
have no inferable type and default to `text`. That made
`national_morale - CASE ...` fail with
"operator does not exist: integer - text", which threw on EVERY combat
resolution. Because the auto-advance loop swallows exceptions, combat silently
never happened (units stayed at full effectiveness) and the tick counter froze.

The fix casts the CASE branches to INTEGER. This test scans the orchestrator
source to ensure those explicit casts stay in place, since the failure only
reproduces against a live Postgres/asyncpg backend (the unit-test fake session
cannot catch it).
"""

import re
from pathlib import Path


def test_morale_update_casts_case_branches_to_integer():
    src = (
        Path(__file__).resolve().parent.parent / "core" / "orchestrator.py"
    ).read_text(encoding="utf-8")

    # Locate the morale UPDATE and assert its CASE branches are integer-cast.
    assert "national_morale - CASE" in src, "morale update query not found"
    assert re.search(r"THEN\s+CAST\(:la AS INTEGER\)", src), (
        "morale update CASE 'THEN' branch must cast :la to INTEGER "
        "(else asyncpg treats it as text -> 'integer - text' error)"
    )
    assert re.search(r"ELSE\s+CAST\(:lb AS INTEGER\)", src), (
        "morale update CASE 'ELSE' branch must cast :lb to INTEGER "
        "(else asyncpg treats it as text -> 'integer - text' error)"
    )
