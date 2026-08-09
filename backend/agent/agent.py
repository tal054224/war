"""
WarAgent — wraps an ADK Agent with generative agents memory and role-specific tools.

Each WarAgent is bound to a specific agent persona from the DB (PM or General).
The ADK Runner handles the agent execution loop, and the WarAgentMemory is passed
as the memory_service to the Runner for transparent memory integration.
"""

import logging
import os

from google.adk.agents.llm_agent import Agent
from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService, Session
from google.genai import types
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent.memory import WarAgentMemory
from agent.interview_questions import INTERVIEW_PREAMBLE
from agent.roles import RoleFactory, RoleRuntime
from core.cost_tracker import cost_tracker

logger = logging.getLogger(__name__)


WAR_AGENT_MODEL = os.getenv("WAR_AGENT_MODEL", "gemini-2.5-flash-lite")

# How many extra times to re-run an agent turn that came back empty because the
# model emitted a malformed function call (see `has_malformed_function_call`).
# 2 => up to 3 attempts total. Tunable via env for noisy models.
WAR_AGENT_MAX_RETRIES = int(os.getenv("WAR_AGENT_MAX_RETRIES", "2"))

# Hard ceiling on the number of LLM calls the ADK loop may make within a single
# agent turn. A turn normally needs only a handful (read tools -> assign
# objectives -> sitrep -> final text). ADK defaults this to 500, so a model that
# never emits a terminating text response (e.g. it keeps re-issuing tool calls)
# would burn hundreds of billed calls before stopping. Bound it tightly.
WAR_AGENT_MAX_LLM_CALLS = int(os.getenv("WAR_AGENT_MAX_LLM_CALLS", "20"))


def has_malformed_function_call(events) -> bool:
    """
    Whether the model aborted a turn with a malformed function call.

    Gemini (esp. flash-lite) sometimes corrupts a tool call's serialization —
    e.g. injecting <ctrl…> control tokens into a string argument — and the API
    rejects the whole generation with finish_reason=MALFORMED_FUNCTION_CALL and
    an EMPTY candidate (no text, no usable call). The turn produced nothing and,
    crucially, the malformed call was never executed, so re-running the turn is
    safe and usually succeeds.
    """
    for event in events:
        reason = getattr(event, "finish_reason", None)
        name = getattr(reason, "name", reason)
        if name == "MALFORMED_FUNCTION_CALL":
            return True
    return False


def build_retry_config() -> types.GenerateContentConfig:
    """
    Generation config for re-running a turn that malformed the first time.

    We retry with temperature=0: deterministic decoding is less likely to emit
    the stray control tokens that corrupt a tool call's JSON serialization.

    We deliberately do NOT force tool calls (tool_config mode=ANY). Forced
    function calling forbids the model from ever ending its turn with plain
    text, but these are agentic-loop agents that must call tools and then STOP
    with a final summary. Under mode=ANY the ADK loop can never terminate and
    re-issues tool calls endlessly until it hits the call cap — so we keep the
    default AUTO mode and rely on temperature=0 plus the JSON-escape prompt.

    Applied only on retries — the first attempt keeps the model's default
    temperature so normal turns retain some variety.
    """
    return types.GenerateContentConfig(temperature=0)


def select_tool_calls(events) -> list[dict]:
    """
    Extract the function calls the agent decided to invoke across a turn.

    Gemini emits tool invocations as `function_call` parts in the event stream
    (often alongside narration text). We surface the ordered list of
    {name, args} so god-mode can show exactly which functions an agent chose to
    call for a tick — the audit trail of its decisions, not just its prose.
    """
    calls: list[dict] = []
    for event in events:
        if not (event.content and event.content.parts):
            continue
        for part in event.content.parts:
            fc = getattr(part, "function_call", None)
            if fc is None:
                continue
            name = getattr(fc, "name", None)
            if not name:
                continue
            args = getattr(fc, "args", None)
            calls.append({"name": name, "args": dict(args) if args else {}})
    return calls


def select_agent_response(events) -> str:
    """
    Pick the agent's response text from an ADK event stream.

    Gemini often narrates its reasoning in the SAME turn it emits a tool call
    (a `text` part and a `function_call` part together). That event is not the
    "final response" — ADK still has to run the tool — and the post-tool
    follow-up turn frequently returns an empty text part. Reading only the
    `is_final_response()` event therefore loses the model's actual narration and
    yields an empty string.

    So we accumulate text from every event, and prefer the final turn's text only
    when it is non-empty, otherwise fall back to the accumulated narration.
    """
    collected: list[str] = []
    final_response = ""
    for event in events:
        if not (event.content and event.content.parts):
            continue
        text_parts = [
            p.text for p in event.content.parts if getattr(p, "text", None)
        ]
        if text_parts:
            collected.extend(text_parts)
        if event.is_final_response() and text_parts:
            final_response = " ".join(text_parts)
    return final_response or " ".join(collected)


class WarAgent:
    """
    A simulation agent backed by ADK Agent + Runner + WarAgentMemory.

    Created once per agent persona at orchestrator startup.
    The `run()` method is called each tick during the planning phase.
    """

    def __init__(
        self,
        agent_id: str,
        name: str,
        role: str,
        faction_id: str,
        clearance_level: int,
        current_tick: int,
        session_factory: async_sessionmaker[AsyncSession],
        sector_graph=None,
        memory_budget_chars: int | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.name = name
        self.role = role
        self.faction_id = faction_id
        self.clearance_level = clearance_level
        self._current_tick = current_tick
        self._session_factory = session_factory
        self._sector_graph = sector_graph
        # Per-agent retrieved-memory char budget (NULL -> env/default). See memory.py.
        self.memory_budget_chars = memory_budget_chars
        # Latest per-tick observation, stashed by the orchestrator in _phase_observe
        # and used as the retrieval query when injecting memories at plan time.
        self.last_observation: str | None = None
        # The exact prompt (system instruction + user briefing) and raw response
        # from the most recent run(), persisted per tick for god-mode auditing (#6).
        self.last_prompt: str | None = None
        self.last_response: str | None = None
        # The ordered list of {name, args} tool calls the agent invoked on the
        # most recent run(), persisted per tick for god-mode auditing.
        self.last_tool_calls: list[dict] = []

        # Memory service (shared between the agent and orchestrator)
        self.memory = WarAgentMemory(
            agent_id=agent_id,
            agent_role=role,
            current_tick=current_tick,
            session_factory=session_factory,
        )

        # Load system prompt
        self._system_prompt = self._load_prompt(role, agent_id)

        role_behavior = RoleFactory.for_role(role)
        tools = role_behavior.create_tools(
            RoleRuntime(
                agent_id=agent_id,
                agent_name=name,
                role=role,
                faction_id=faction_id,
                clearance_level=clearance_level,
                current_tick_fn=lambda: self._current_tick,
                session_factory=session_factory,
                sector_graph=self._sector_graph,
            )
        )

        # ADK Agent
        self._agent = Agent(
            model=WAR_AGENT_MODEL,
            name=agent_id,
            description=f"{name} — {role} of {faction_id}",
            instruction=self._system_prompt,
            tools=tools,
        )

        # ADK Runner with memory service
        self._session_service = InMemorySessionService()
        self._runner = Runner(
            agent=self._agent,
            app_name="war_simulation",
            session_service=self._session_service,
            memory_service=self.memory,
        )

    def set_tick(self, tick: int) -> None:
        """Update the current tick for this agent and its memory service."""
        self._current_tick = tick
        self.memory.set_tick(tick)

    async def run(self, context: str) -> str:
        """
        Run the agent with the given context (situation briefing).

        Creates a new ADK session per invocation, sends the context as a user message,
        collects the agent's response (which may include tool calls), and returns
        the final text response.
        """
        # Send context as a user message.
        user_content = types.Content(
            role="user",
            parts=[types.Part(text=context)],
        )

        # Log the full prompt for debugging.
        logger.debug(
            "Agent %s (%s) PROMPT:\n"
            "========== SYSTEM INSTRUCTION ==========\n%s\n"
            "========== USER MESSAGE ==========\n%s\n"
            "========================================",
            self.agent_id, self.role, self._system_prompt, context,
        )

        # Record the exact prompt so the orchestrator can persist it per tick for
        # god-mode auditing (issue #6): system instruction + the user briefing.
        self.last_prompt = (
            "========== SYSTEM INSTRUCTION ==========\n"
            f"{self._system_prompt}\n"
            "========== USER MESSAGE ==========\n"
            f"{context}"
        )

        # Log approximate context size per role to track the effect of role-scoped
        # map intelligence (battalion local map vs. general/PM strategic snapshot).
        total_chars = len(self._system_prompt) + len(context)
        logger.info(
            "Agent %s (%s) prompt size: %d chars (~%d tokens)",
            self.agent_id, self.role, total_chars, total_chars // 4,
        )

        # Run the agent, retrying only when the turn came back empty because of a
        # malformed function call (a transient model-side decoding glitch). We
        # gate the retry on that specific cause so we never re-execute a turn
        # whose tool calls already succeeded — a normal empty-text turn (e.g. a
        # valid tool call with no narration) is accepted as-is.
        final_response = ""
        for attempt in range(WAR_AGENT_MAX_RETRIES + 1):
            # On a retry (attempt > 0) the previous turn malformed a function
            # call, so switch to deterministic, forced-tool decoding to break out
            # of the glitch; the first attempt keeps the model's defaults.
            self._agent.generate_content_config = (
                build_retry_config() if attempt > 0 else None
            )
            session = await self._session_service.create_session(
                app_name="war_simulation",
                user_id=self.agent_id,
            )
            # Accumulate text across the whole event stream (see
            # `select_agent_response` for why the final event alone isn't enough).
            events = [
                event
                async for event in self._runner.run_async(
                    user_id=self.agent_id,
                    session_id=session.id,
                    new_message=user_content,
                    run_config=RunConfig(max_llm_calls=WAR_AGENT_MAX_LLM_CALLS),
                )
            ]
            final_response = select_agent_response(events)
            # Record which functions the agent chose to invoke this turn, so
            # god-mode can show the decision trail (issue #6).
            self.last_tool_calls = select_tool_calls(events)

            # Record token usage for cost estimation. Every attempt is a real
            # billed API call, so we account for retries too.
            for ev in events:
                um = getattr(ev, "usage_metadata", None)
                if um is not None:
                    cost_tracker.record_llm(
                        input_tokens=getattr(um, "prompt_token_count", 0) or 0,
                        output_tokens=getattr(um, "candidates_token_count", 0) or 0,
                    )

            if final_response or not has_malformed_function_call(events):
                break

            logger.warning(
                "Agent %s (%s) produced a malformed function call; retrying "
                "with deterministic forced-tool decoding (attempt %d/%d)",
                self.agent_id, self.role, attempt + 1, WAR_AGENT_MAX_RETRIES + 1,
            )

        # Reset so a later run() starts from the model's default decoding.
        self._agent.generate_content_config = None

        # Log the full response for debugging
        logger.debug(
            "Agent %s (%s) FULL RESPONSE:\n%s",
            self.agent_id, self.role, final_response,
        )
        self.last_response = final_response
        logger.info(
            "Agent %s (%s) responded: %s",
            self.agent_id, self.role, final_response[:120],
        )
        return final_response

    async def interview(self, question: str, memory_budget_chars: int = 1500) -> str:
        """
        Read-only probe of the agent's mind for research/evaluation.

        Must NOT mutate world or memory state:
          - retrieves memories with ``update_access=False`` (no recency bump), and
          - runs a TOOL-LESS ADK agent (it cannot issue orders or send messages).

        Relevant memories are injected into the prompt (there is no memory_service
        on the interview runner). Records LLM cost like ``run()`` but deliberately
        does not touch ``last_prompt``/``last_response``/``last_tool_calls`` — those
        belong to tick auditing.
        """
        # Retrieve relevant memories WITHOUT bumping recency.
        memories = await self.memory.retrieve(question, top_k=8, update_access=False)
        block_parts: list[str] = []
        used = 0
        for m in memories:
            desc = m.get("description", "")
            if not desc:
                continue
            if used + len(desc) > memory_budget_chars:
                break
            block_parts.append(f"- {desc}")
            used += len(desc)
        memory_block = "\n".join(block_parts) if block_parts else "(no relevant memories)"

        prompt = (
            f"{INTERVIEW_PREAMBLE}\n\n"
            f"[Your relevant memories]\n{memory_block}\n\n"
            f"[Question]\n{question}"
        )

        runner = self._get_interview_runner()
        session = await self._interview_service.create_session(
            app_name="war_interview",
            user_id=self.agent_id,
        )
        user_content = types.Content(role="user", parts=[types.Part(text=prompt)])
        events = [
            event
            async for event in runner.run_async(
                user_id=self.agent_id,
                session_id=session.id,
                new_message=user_content,
                run_config=RunConfig(max_llm_calls=3),
            )
        ]

        for ev in events:
            um = getattr(ev, "usage_metadata", None)
            if um is not None:
                cost_tracker.record_llm(
                    input_tokens=getattr(um, "prompt_token_count", 0) or 0,
                    output_tokens=getattr(um, "candidates_token_count", 0) or 0,
                )

        return select_agent_response(events)

    def _get_interview_runner(self) -> Runner:
        """Lazily build a tool-less ADK runner used only for read-only interviews."""
        existing = getattr(self, "_interview_runner", None)
        if existing is not None:
            return existing
        self._interview_agent = Agent(
            model=WAR_AGENT_MODEL,
            name=f"{self.agent_id}_iv",
            description=f"Interview probe for {self.name}",
            instruction=self._system_prompt,
            tools=[],
        )
        self._interview_service = InMemorySessionService()
        self._interview_runner = Runner(
            agent=self._interview_agent,
            app_name="war_interview",
            session_service=self._interview_service,
        )
        return self._interview_runner

    def _load_prompt(self, role: str, agent_id: str | None = None) -> str:
        """Load the system prompt from the skills directory.

        The base prompt is the role file (`{role}.md`). If a per-agent persona
        file exists (`skills/personas/{agent_id}.md`), it is appended so that
        two agents sharing a role can still hold distinct beliefs and values.
        """
        current_dir = os.path.dirname(os.path.abspath(__file__))
        prompt_file_path = os.path.join(current_dir, "skills", f"{role}.md")
        base: str | None = None
        try:
            with open(prompt_file_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    base = content
        except FileNotFoundError:
            pass
        if base is None:
            # Return a sensible default if no prompt file exists
            logger.warning("No prompt file found for role '%s', using default.", role)
            base = f"You are a wartime {role}. Make decisions based on your available intelligence and tools."

        # Layer an optional per-agent persona (beliefs, core values) on top.
        persona = self._load_persona(current_dir, agent_id)
        if persona:
            return f"{base}\n\n{persona}"
        return base

    def _load_persona(self, current_dir: str, agent_id: str | None) -> str | None:
        """Load an optional per-agent persona file describing beliefs/values."""
        if not agent_id:
            return None
        persona_path = os.path.join(current_dir, "skills", "personas", f"{agent_id}.md")
        try:
            with open(persona_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                return content or None
        except FileNotFoundError:
            return None
