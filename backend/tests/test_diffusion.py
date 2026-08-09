"""Tests for the information-diffusion tracer (core/diffusion.py)."""

import pytest

from core.diffusion import (
    AgentInfo,
    build_diffusion_timeline,
    parse_terms,
    keyword_first_exposure,
    compute_diffusion,
)
from tests.conftest import make_session_factory


def _pop():
    return [
        AgentInfo("blue_pm", "pm", "blue"),
        AgentInfo("blue_gen", "general", "blue"),
        AgentInfo("red_pm", "pm", "red"),
        AgentInfo("red_gen", "general", "red"),
    ]


# --------------------------------------------------------------------------- #
# build_diffusion_timeline
# --------------------------------------------------------------------------- #

def test_timeline_cumulative_and_fractions():
    first = {"blue_pm": 1, "blue_gen": 3, "red_pm": 2}
    tl = build_diffusion_timeline(first, _pop(), 0, 3)
    assert [t["aware"] for t in tl] == [0, 1, 2, 3]
    assert tl[0]["aware_fraction"] == 0.0
    assert tl[3]["aware_fraction"] == pytest.approx(3 / 4)


def test_timeline_per_faction_split_and_fraction():
    first = {"blue_pm": 1, "red_pm": 1}
    tl = build_diffusion_timeline(first, _pop(), 0, 1)
    last = tl[-1]
    assert last["by_faction"] == {"blue": 1, "red": 1}
    assert last["by_faction_fraction"]["blue"] == pytest.approx(0.5)
    assert last["by_faction_fraction"]["red"] == pytest.approx(0.5)


def test_timeline_none_exposure_never_counted():
    first = {"blue_pm": None, "blue_gen": 2}
    tl = build_diffusion_timeline(first, _pop(), 0, 5)
    assert tl[-1]["aware"] == 1  # only blue_gen


def test_timeline_monotonic_non_decreasing():
    first = {"blue_pm": 0, "blue_gen": 2, "red_pm": 4}
    tl = build_diffusion_timeline(first, _pop(), 0, 5)
    counts = [t["aware"] for t in tl]
    assert counts == sorted(counts)


def test_timeline_empty_faction_no_divide_by_zero():
    agents = [AgentInfo("blue_pm", "pm", "blue")]  # no red faction
    tl = build_diffusion_timeline({"blue_pm": 0}, agents, 0, 0)
    # blue fraction is 1.0; no red key present -> no crash
    assert tl[0]["by_faction_fraction"]["blue"] == pytest.approx(1.0)


def test_timeline_empty_population():
    tl = build_diffusion_timeline({}, [], 0, 2)
    assert all(t["aware_fraction"] == 0.0 for t in tl)


# --------------------------------------------------------------------------- #
# parse_terms
# --------------------------------------------------------------------------- #

def test_parse_terms_comma_split_and_trim():
    assert parse_terms("Northern Sector, Assault ,  ") == ["northern sector", "assault"]


def test_parse_terms_single_phrase():
    assert parse_terms("enemy assault north") == ["enemy assault north"]


def test_parse_terms_empty():
    assert parse_terms("   ") == []


# --------------------------------------------------------------------------- #
# keyword_first_exposure
# --------------------------------------------------------------------------- #

def test_keyword_memory_match():
    mem = [{"agent_id": "blue_pm", "tick_created": 3, "description": "The northern ASSAULT began"}]
    first, ev = keyword_first_exposure(mem, [], _pop(), ["assault"], to_tick=10)
    assert first == {"blue_pm": 3}
    assert ev[0]["source"] == "memory"
    assert ev[0]["matched_term"] == "assault"


def test_keyword_inbox_direct_target():
    inbox = [{"faction_id": "blue", "target_agent_id": "blue_gen",
              "tick_published": 2, "content": "assault imminent", "topic": "intel"}]
    first, _ = keyword_first_exposure([], inbox, _pop(), ["assault"], to_tick=10)
    assert first == {"blue_gen": 2}


def test_keyword_inbox_faction_broadcast_expands():
    inbox = [{"faction_id": "blue", "target_agent_id": None,
              "tick_published": 1, "content": "assault warning", "topic": "press"}]
    first, _ = keyword_first_exposure([], inbox, _pop(), ["assault"], to_tick=10)
    assert set(first) == {"blue_pm", "blue_gen"}
    assert all(t == 1 for t in first.values())


def test_keyword_inbox_global_reaches_everyone():
    inbox = [{"faction_id": None, "target_agent_id": None,
              "tick_published": 5, "content": "public assault news", "topic": "press"}]
    first, _ = keyword_first_exposure([], inbox, _pop(), ["assault"], to_tick=10)
    assert set(first) == {"blue_pm", "blue_gen", "red_pm", "red_gen"}


def test_keyword_earliest_of_memory_and_inbox_wins():
    mem = [{"agent_id": "blue_pm", "tick_created": 6, "description": "assault recalled"}]
    inbox = [{"faction_id": "blue", "target_agent_id": "blue_pm",
              "tick_published": 2, "content": "assault alert", "topic": "intel"}]
    first, ev = keyword_first_exposure(mem, inbox, _pop(), ["assault"], to_tick=10)
    assert first["blue_pm"] == 2
    assert ev[0]["source"] == "inbox"


def test_keyword_respects_to_tick_bound():
    mem = [{"agent_id": "blue_pm", "tick_created": 9, "description": "assault"}]
    first, _ = keyword_first_exposure(mem, [], _pop(), ["assault"], to_tick=5)
    assert first == {}


def test_keyword_case_insensitive():
    mem = [{"agent_id": "blue_pm", "tick_created": 1, "description": "NORTHERN Sector fell"}]
    first, _ = keyword_first_exposure(mem, [], _pop(), ["northern sector"], to_tick=10)
    assert first == {"blue_pm": 1}


def test_keyword_no_match_empty():
    mem = [{"agent_id": "blue_pm", "tick_created": 1, "description": "quiet day"}]
    first, ev = keyword_first_exposure(mem, [], _pop(), ["assault"], to_tick=10)
    assert first == {} and ev == []


# --------------------------------------------------------------------------- #
# compute_diffusion (keyword path via FakeSession)
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_compute_diffusion_keyword_payload_shape():
    factory = make_session_factory({
        "FROM agents": [
            {"agent_id": "blue_pm", "role": "pm", "faction_id": "blue"},
            {"agent_id": "red_pm", "role": "pm", "faction_id": "red"},
        ],
        "FROM agent_memories": [
            {"agent_id": "blue_pm", "tick_created": 2, "description": "assault north"},
        ],
        "FROM intelligence_reports": [],
    })
    payload = await compute_diffusion(
        factory, query_text="assault", method="keyword",
        threshold=0.6, from_tick=0, to_tick=3,
    )
    assert payload["method"] == "keyword"
    assert payload["total_agents"] == 2
    assert payload["faction_totals"] == {"blue": 1, "red": 1}
    assert len(payload["timeline"]) == 4
    assert payload["first_exposure"][0]["agent_id"] == "blue_pm"
    assert payload["first_exposure"][0]["source"] == "memory"
    assert payload["unaware"][0]["agent_id"] == "red_pm"


@pytest.mark.asyncio
async def test_compute_diffusion_embedding_calls_embed(monkeypatch):
    import core.diffusion as diff

    async def fake_embed_query(text):
        return [0.0] * 768

    monkeypatch.setattr(diff.embedding, "embed_query", fake_embed_query)
    factory = make_session_factory({
        "FROM agents": [{"agent_id": "blue_pm", "role": "pm", "faction_id": "blue"}],
        # embedding SELECT DISTINCT ON returns one hit
        "WITH sims": [
            {"agent_id": "blue_pm", "first_tick": 1,
             "memory_id": 10, "description": "assault", "similarity": 0.8},
        ],
    })
    payload = await compute_diffusion(
        factory, query_text="assault", method="embedding",
        threshold=0.6, from_tick=0, to_tick=2,
    )
    assert payload["method"] == "embedding"
    assert payload["first_exposure"][0]["similarity"] == pytest.approx(0.8)
