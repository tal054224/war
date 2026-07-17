"""
Regression test for capturing an agent's response text from the ADK event stream.

Reproduces the observed bug (see debug logs): Gemini narrates its reasoning in
the same turn it emits a tool call, and the post-tool follow-up turn returns an
empty text part. Reading only the `is_final_response()` event lost the narration
and produced an empty response. `select_agent_response` must preserve it.
"""

from agent.agent import (
    select_agent_response,
    has_malformed_function_call,
    build_retry_config,
    select_tool_calls,
)


class FakePart:
    def __init__(self, text=None, function_call=None):
        self.text = text
        self.function_call = function_call


class FakeContent:
    def __init__(self, parts):
        self.parts = parts


class FakeEvent:
    def __init__(self, parts, is_final, finish_reason=None):
        self.content = FakeContent(parts) if parts is not None else None
        self._is_final = is_final
        self.finish_reason = finish_reason

    def is_final_response(self):
        return self._is_final


def test_keeps_narration_emitted_alongside_a_tool_call_when_final_turn_is_empty():
    # Turn 1: text + function_call together — NOT final (the tool still runs).
    turn1 = FakeEvent(
        parts=[
            FakePart(text="I will also ask for a situation report from both generals."),
            FakePart(function_call={"name": "request_situation_report"}),
        ],
        is_final=False,
    )
    # Turn 2 (after the tool ran): empty text, and this is the final response.
    turn2 = FakeEvent(parts=[FakePart(text="")], is_final=True)

    assert select_agent_response([turn1, turn2]) == (
        "I will also ask for a situation report from both generals."
    )


def test_prefers_the_final_turn_text_when_present():
    turn1 = FakeEvent(parts=[FakePart(text="thinking…")], is_final=False)
    turn2 = FakeEvent(parts=[FakePart(text="Final decision: hold the line.")], is_final=True)

    assert select_agent_response([turn1, turn2]) == "Final decision: hold the line."


def test_returns_empty_string_when_no_text_is_produced():
    only_call = FakeEvent(parts=[FakePart(function_call={"name": "noop"})], is_final=True)
    assert select_agent_response([only_call]) == ""


class FakeReason:
    """Mimics google.genai types.FinishReason (has a `.name`)."""

    def __init__(self, name):
        self.name = name


def test_detects_a_malformed_function_call_finish_reason():
    good = FakeEvent(parts=[FakePart(text="hi")], is_final=False)
    # Empty candidate with finish_reason MALFORMED_FUNCTION_CALL (content: {}).
    malformed = FakeEvent(parts=None, is_final=True,
                          finish_reason=FakeReason("MALFORMED_FUNCTION_CALL"))
    assert has_malformed_function_call([good, malformed]) is True


def test_no_malformed_call_on_a_normal_stop():
    stop = FakeEvent(parts=[FakePart(text="done")], is_final=True,
                     finish_reason=FakeReason("STOP"))
    assert has_malformed_function_call([stop]) is False


def test_retry_config_uses_deterministic_decoding_without_forcing_tool_calls():
    # On a malformed retry we want deterministic decoding (temperature 0) to
    # avoid the stray tokens that corrupt tool-call JSON. We must NOT force a
    # function call (tool_config mode=ANY): these agents call tools and then
    # STOP with a text summary, and forcing a call every turn makes the ADK
    # loop run forever.
    config = build_retry_config()

    assert config.temperature == 0
    assert config.tool_config is None


class FakeFunctionCall:
    """Mimics google.genai types.FunctionCall (has `.name` and `.args`)."""

    def __init__(self, name, args=None):
        self.name = name
        self.args = args


def test_select_tool_calls_collects_invoked_function_names_in_order():
    # A PM turn: narrates + calls two tools, then a follow-up call.
    turn1 = FakeEvent(
        parts=[
            FakePart(text="I'll get the map and brief the general."),
            FakePart(function_call=FakeFunctionCall("get_strategic_map")),
        ],
        is_final=False,
    )
    turn2 = FakeEvent(
        parts=[FakePart(function_call=FakeFunctionCall(
            "issue_directive", {"target_general_id": "blue_general", "content": "Hold."}))],
        is_final=False,
    )
    turn3 = FakeEvent(parts=[FakePart(text="Done.")], is_final=True)

    calls = select_tool_calls([turn1, turn2, turn3])

    assert [c["name"] for c in calls] == ["get_strategic_map", "issue_directive"]
    assert calls[1]["args"] == {"target_general_id": "blue_general", "content": "Hold."}


def test_select_tool_calls_empty_when_no_function_calls():
    only_text = FakeEvent(parts=[FakePart(text="just talking")], is_final=True)
    assert select_tool_calls([only_text]) == []

