from google.adk.events import Event
from google.adk.sessions import Session
from google.adk.memory import MemoryEntry
from typing_extensions import override
from google.adk.memory.base_memory_service import BaseMemoryService
from google.adk.memory.base_memory_service import SearchMemoryResponse
import threading
from collections.abc import Mapping
from collections.abc import Sequence


class WarAgentMemory(BaseMemoryService):
    def __init__(self, tick: int) -> None:
        self._lock = threading.Lock()
        self._tick = tick

    @override
    async def add_session_to_memory(self, session: Session) -> None:
        with self._lock:
            pass

    @override
    async def search_memory(
        self, *, app_name: str, user_id: str, query: str
    ) -> SearchMemoryResponse:
        with self._lock:
            pass
        return SearchMemoryResponse()

    @override
    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        with self._lock:
            pass
        return None

    @override
    async def add_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memories: Sequence[MemoryEntry],
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        with self._lock:
            pass
        return None

    async def _embeed(self, text: str) -> str:
        return ""

