from backend.agent.memory import WarAgentMemory
from google.adk.artifacts import base_artifact_service
import os
from google.adk.flows.llm_flows import base_llm_flow
from google.adk.agents.llm_agent import Agent


class WarAgent:
    def __init__(self, role, description, tick) -> None:
        self.role = role
        self.description = description
        self._tick = tick
        self._memory = WarAgentMemory(tick)
        self.prompt = self._load_initial_prompt(role)
        self.agent = Agent(
            model="<FILL_IN_MODEL>",
            name=self.role,
            description=self.description,
            instruction=self.prompt,
            tools=[
                self._memory.search_memory,
                self._memory.add_events_to_memory,
                self._memory.add_memory,
            ],
        )

    def _load_initial_prompt(self, role: str) -> str:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        prompt_file_path = os.path.join(current_dir, "skills", f"{role}.md")
        try:
            with open(prompt_file_path, "r", encoding="utf-8") as f:
                return f.read().strip()
        except FileNotFoundError:
            raise FileNotFoundError(
                f"Prompt file for role '{role}' not found at {prompt_file_path}"
            )

    def wakeup(self, message: str):
        pass
