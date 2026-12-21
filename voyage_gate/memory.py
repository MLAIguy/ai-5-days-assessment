"""Non-blocking asynchronous memory consolidation manager for VoyageGate.

Dispatches expensive long-term MemoryService consolidation (`add_session_to_memory` /
`add_memory`) via `asyncio.create_task` outside the critical request path, scrubbing
all PII before persistence.
"""

from __future__ import annotations

import asyncio
import functools
import os
from typing import Any

from google.adk.memory import BaseMemoryService, InMemoryMemoryService
from google.adk.memory.memory_entry import MemoryEntry
from google.genai import types

from voyage_gate.privacy import sanitize_session_copy, sanitize_value

# Strong references to in-flight background tasks so GC never drops pending tasks
_BACKGROUND_MEMORY_TASKS: set[asyncio.Task[None]] = set()


@functools.cache
def get_shared_memory_service() -> BaseMemoryService:
    """Return process-wide MemoryService (Vertex Memory Bank in cloud, in-memory locally)."""
    if agent_engine_id := os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ID"):
        from google.adk.memory import VertexAiMemoryBankService

        return VertexAiMemoryBankService(
            project=os.environ.get("GOOGLE_CLOUD_PROJECT"),
            location=os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_LOCATION")
            or os.environ.get("GOOGLE_CLOUD_LOCATION"),
            agent_engine_id=agent_engine_id,
        )
    return InMemoryMemoryService()


def _track_background_task(coro: Any) -> asyncio.Task[None]:
    """Schedule a fire-and-forget coroutine on the running event loop with safe cleanup."""
    task: asyncio.Task[None] = asyncio.create_task(coro)
    _BACKGROUND_MEMORY_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_MEMORY_TASKS.discard)
    return task


async def _consolidate_session_worker(
    session: Any,
    memory_service: BaseMemoryService,
) -> None:
    """Background worker that scrubs PII and indexes session history into MemoryService."""
    from voyage_gate.observability import log_structured

    try:
        sanitized_session = sanitize_session_copy(session)
        await memory_service.add_session_to_memory(sanitized_session)
        log_structured(
            "memory_consolidation_completed",
            mode="background_async_task",
            target_session_id=getattr(sanitized_session, "id", "unknown"),
        )
    except Exception as exc:
        log_structured(
            "memory_consolidation_failed",
            mode="background_async_task",
            error=str(exc),
        )


async def _index_preference_entry_worker(
    user_id: str,
    app_name: str,
    summary_text: str,
    memory_service: BaseMemoryService,
) -> None:
    """Background worker indexing a PII-scrubbed preference note into MemoryService."""
    from voyage_gate.observability import log_structured

    try:
        clean_text = str(sanitize_value(summary_text))
        entry = MemoryEntry(
            content=types.Content(
                role="user",
                parts=[types.Part.from_text(text=clean_text)],
            ),
            author="intake_and_memory_agent",
        )
        add_fn = getattr(memory_service, "add_memory", None)
        if callable(add_fn):
            await add_fn(app_name=app_name, user_id=user_id, memories=[entry])
        log_structured("preference_memory_indexed_bg", user_id=user_id)
    except Exception as exc:
        log_structured("preference_memory_index_skipped", reason=str(exc))


def schedule_session_memory_consolidation(
    session: Any,
    memory_service: BaseMemoryService | None = None,
) -> asyncio.Task[None] | None:
    """Schedule non-blocking background session consolidation (`asyncio.create_task`).

    Returns immediately (<0.1ms) without blocking the active agent/HTTP response turn.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return None

    svc = memory_service or get_shared_memory_service()
    return _track_background_task(_consolidate_session_worker(session, svc))


def schedule_preference_memory_indexing(
    *,
    app_name: str,
    user_id: str,
    summary_text: str,
    memory_service: BaseMemoryService | None = None,
) -> asyncio.Task[None] | None:
    """Schedule non-blocking background preference indexing (`asyncio.create_task`)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return None

    svc = memory_service or get_shared_memory_service()
    return _track_background_task(
        _index_preference_entry_worker(user_id, app_name, summary_text, svc)
    )


async def drain_background_memory_tasks() -> int:
    """Await any pending background memory tasks (used in tests and graceful shutdown)."""
    pending = list(_BACKGROUND_MEMORY_TASKS)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    return len(pending)
