"""
job_hunter.agents.base
-----------------------
Foundation primitives for the multi-agent system.

Classes:
    AgentStatus  — lifecycle states (IDLE → RUNNING → COMPLETED / FAILED)
    AgentResult  — immutable result container returned by every agent
    BaseAgent    — abstract base class that all specialised agents extend

Usage::

    class MyAgent(BaseAgent):
        async def execute(self, context: Dict[str, Any]) -> AgentResult:
            data = await some_work(context)
            return self.success(data)

    agent = MyAgent("MyAgent")
    result = await agent.run(context={"user_id": 1})
    print(result.status, result.execution_time)
"""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums & Data Classes
# ---------------------------------------------------------------------------

class AgentStatus(Enum):
    """Lifecycle states of an agent execution."""

    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class AgentResult:
    """
    Immutable result returned by every agent after execution.

    Attributes:
        agent_name:     Human-readable agent identifier.
        status:         Final lifecycle state.
        data:           Arbitrary payload produced by the agent.
        error:          Error description when status is FAILED / TIMED_OUT.
        execution_time: Wall-clock seconds the agent took to run.
        metadata:       Optional extra info (retry count, version, etc.).
    """

    agent_name: str
    status: AgentStatus
    data: Any = None
    error: Optional[str] = None
    execution_time: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        """True when the agent finished successfully."""
        return self.status is AgentStatus.COMPLETED

    @property
    def failed(self) -> bool:
        """True when the agent ended in an error state."""
        return self.status in (
            AgentStatus.FAILED,
            AgentStatus.TIMED_OUT,
            AgentStatus.CANCELLED,
        )


# ---------------------------------------------------------------------------
# Base Agent
# ---------------------------------------------------------------------------

class BaseAgent(ABC):
    """
    Abstract base class for every specialised agent.

    Subclasses must implement :meth:`execute` which receives a shared
    context dict and returns an :class:`AgentResult`.

    The :meth:`run` wrapper handles:
        * status transitions (IDLE → RUNNING → COMPLETED / FAILED)
        * wall-clock timing
        * optional per-agent timeout
        * top-level exception safety

    Args:
        name:    Unique human-readable agent name.
        timeout: Maximum seconds the agent is allowed to run (``None`` = no limit).
        retries: Number of retry attempts on failure (default 0 = no retries).
    """

    def __init__(
        self,
        name: str,
        timeout: Optional[float] = None,
        retries: int = 0,
    ) -> None:
        self.name = name
        self.timeout = timeout
        self.retries = retries
        self.status: AgentStatus = AgentStatus.IDLE

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abstractmethod
    async def execute(self, context: Dict[str, Any]) -> AgentResult:
        """
        Run the agent's core logic.

        Args:
            context: Shared state dict populated by previous agents and
                     the orchestrator.

        Returns:
            AgentResult with status and data payload.
        """
        ...

    # ------------------------------------------------------------------
    # Public runner (wraps execute with timing, timeout, retries)
    # ------------------------------------------------------------------

    async def run(self, context: Dict[str, Any]) -> AgentResult:
        """
        Execute the agent with lifecycle management.

        Handles:
            1. Status transitions
            2. Wall-clock timing
            3. Timeout enforcement
            4. Automatic retries on failure
            5. Top-level exception catch

        Returns:
            AgentResult — always returns, never raises.
        """
        self.status = AgentStatus.RUNNING
        logger.info("[%s] Starting execution …", self.name)

        last_error: Optional[str] = None
        attempts = self.retries + 1  # first attempt + N retries

        for attempt in range(1, attempts + 1):
            start = time.perf_counter()
            try:
                if self.timeout:
                    result = await asyncio.wait_for(
                        self.execute(context), timeout=self.timeout
                    )
                else:
                    result = await self.execute(context)

                elapsed = time.perf_counter() - start

                # Ensure the result carries accurate timing
                result = AgentResult(
                    agent_name=result.agent_name,
                    status=result.status,
                    data=result.data,
                    error=result.error,
                    execution_time=elapsed,
                    metadata={**result.metadata, "attempt": attempt},
                )

                if result.succeeded:
                    self.status = AgentStatus.COMPLETED
                    logger.info(
                        "[%s] Completed in %.2fs (attempt %d/%d)",
                        self.name, elapsed, attempt, attempts,
                    )
                    return result

                # Agent returned a non-success result — treat as failure
                last_error = result.error or "Agent returned non-success status"

            except asyncio.TimeoutError:
                elapsed = time.perf_counter() - start
                last_error = f"Timed out after {self.timeout}s"
                self.status = AgentStatus.TIMED_OUT
                logger.warning(
                    "[%s] Timed out (attempt %d/%d)",
                    self.name, attempt, attempts,
                )

            except Exception as exc:
                elapsed = time.perf_counter() - start
                last_error = str(exc)
                logger.error(
                    "[%s] Failed (attempt %d/%d): %s",
                    self.name, attempt, attempts, exc,
                    exc_info=True,
                )

            # Back-off before retry (exponential: 1s, 2s, 4s …)
            if attempt < attempts:
                backoff = min(2 ** (attempt - 1), 30)
                logger.info("[%s] Retrying in %ds …", self.name, backoff)
                await asyncio.sleep(backoff)

        # All attempts exhausted
        self.status = AgentStatus.FAILED
        logger.error("[%s] All %d attempt(s) failed: %s", self.name, attempts, last_error)
        return AgentResult(
            agent_name=self.name,
            status=self.status,
            data=None,
            error=last_error,
            execution_time=elapsed,  # type: ignore[possibly-undefined]
            metadata={"attempts": attempts},
        )

    # ------------------------------------------------------------------
    # Convenience helpers for subclasses
    # ------------------------------------------------------------------

    def success(self, data: Any, *, metadata: Optional[Dict[str, Any]] = None) -> AgentResult:
        """Shortcut to build a COMPLETED result."""
        return AgentResult(
            agent_name=self.name,
            status=AgentStatus.COMPLETED,
            data=data,
            metadata=metadata or {},
        )

    def failure(self, error: str, *, metadata: Optional[Dict[str, Any]] = None) -> AgentResult:
        """Shortcut to build a FAILED result."""
        return AgentResult(
            agent_name=self.name,
            status=AgentStatus.FAILED,
            data=None,
            error=error,
            metadata=metadata or {},
        )

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(name='{self.name}', status={self.status.value})>"
