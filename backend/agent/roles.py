from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

import networkx as nx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent.tools import (
    create_battalion_tools,
    create_common_people_tools,
    create_general_tools,
    create_intel_officer_tools,
    create_pm_tools,
    create_press_tools,
)


INTENT_INSTRUCTION = (
    "\n\nWhen you are finished, end your reply with a single line in exactly this "
    "format:\nINTENT: <one concise sentence explaining WHY you made these decisions "
    "this tick>"
)


@dataclass(frozen=True)
class RoleRuntime:
    agent_id: str
    agent_name: str
    role: str
    faction_id: str
    clearance_level: int
    current_tick_fn: Callable[[], int]
    session_factory: async_sessionmaker[AsyncSession]
    sector_graph: nx.Graph | None = None


class RoleBehavior(ABC):
    role: str

    @abstractmethod
    def create_tools(self, runtime: RoleRuntime) -> list:
        raise NotImplementedError

    @abstractmethod
    def build_plan_context(self, agent_name: str, tick: int) -> str:
        raise NotImplementedError


class PmRoleBehavior(RoleBehavior):
    role = "pm"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_pm_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}, the Prime Minister.\n"
            f"Review your intelligence and memories, then issue a strategic directive "
            f"to your theater general.\n\n"
            f"Start by calling read_intel_reports() to see the latest intelligence, "
            f"including one-tick-delayed public mood messages, then issue_directive() to your general."
            + INTENT_INSTRUCTION
        )


class GeneralRoleBehavior(RoleBehavior):
    role = "general"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_general_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}, theater commander.\n"
            f"Read your directive from the PM, review the strategic map, "
            f"then assign an objective to each of your battalion commanders and "
            f"send a situation report back to the PM.\n\n"
            f"Start by calling read_directives() and get_strategic_map()."
            + INTENT_INSTRUCTION
        )


class BattalionRoleBehavior(RoleBehavior):
    role = "battalion_cmdr"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_battalion_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
            sector_graph=runtime.sector_graph,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}.\n"
            f"Read your objective from your general, check your local tactical map "
            f"and unit status, then issue orders to your units and send a situation "
            f"report back to your general.\n\n"
            f"Start by calling read_directives(), get_local_map(), and request_unit_status()."
            + INTENT_INSTRUCTION
        )


class IntelOfficerRoleBehavior(RoleBehavior):
    role = "intel_officer"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_intel_officer_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}, the intelligence officer.\n"
            f"Decide your own collection plan this tick: pick an available collection action, "
            f"cross-reference against own internal state and enemy press OSINT, and determine "
            f"whether to push now, to whom, and with what priority.\n\n"
            f"Start by reading your inbox, then collect intelligence and disseminate only what is actionable."
            + INTENT_INSTRUCTION
        )


class PressRoleBehavior(RoleBehavior):
    role = "press"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_press_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}, the press voice of your faction.\n"
            f"Gather public facts, read enemy press as OSINT, read your own public mood, then publish one press message.\n\n"
            f"Start by calling get_public_situation(), read_enemy_press(), and read_public_mood(), then publish_press_message()."
            + INTENT_INSTRUCTION
        )


class CommonPeopleRoleBehavior(RoleBehavior):
    role = "common_people"

    def create_tools(self, runtime: RoleRuntime) -> list:
        return create_common_people_tools(
            agent_id=runtime.agent_id,
            faction_id=runtime.faction_id,
            clearance_level=runtime.clearance_level,
            current_tick_fn=runtime.current_tick_fn,
            session_factory=runtime.session_factory,
        )

    def build_plan_context(self, agent_name: str, tick: int) -> str:
        return (
            f"It is tick {tick} of the war. You are {agent_name}, the common-people voice of your faction.\n"
            f"Read your faction press, read enemy press as OSINT, assess recent felt war impact, then publish one public mood signal.\n\n"
            f"Start by calling read_faction_press(), read_enemy_press(), and get_war_impact(), then publish_public_mood()."
            + INTENT_INSTRUCTION
        )


class RoleFactory:
    _behaviors: dict[str, type[RoleBehavior]] = {
        PmRoleBehavior.role: PmRoleBehavior,
        GeneralRoleBehavior.role: GeneralRoleBehavior,
        BattalionRoleBehavior.role: BattalionRoleBehavior,
        IntelOfficerRoleBehavior.role: IntelOfficerRoleBehavior,
        PressRoleBehavior.role: PressRoleBehavior,
        CommonPeopleRoleBehavior.role: CommonPeopleRoleBehavior,
    }

    @classmethod
    def for_role(cls, role: str) -> RoleBehavior:
        behavior_cls = cls._behaviors.get(role)
        if behavior_cls is None:
            supported = ", ".join(sorted(cls._behaviors))
            raise ValueError(f"Unsupported role '{role}'. Supported roles: {supported}")
        return behavior_cls()
