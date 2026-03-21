"""
job_hunter.agents.orchestrator
-------------------------------
Dependency-aware agent orchestrator with parallel execution.

The orchestrator:
    1. Accepts agent registrations with dependency declarations.
    2. Builds a directed acyclic graph (DAG) and validates it.
    3. Resolves execution order via topological sort.
    4. Runs independent agents concurrently within each batch.
    5. Feeds results into a shared context for downstream agents.
    6. Persists run metadata to the database.

Usage::

    orch = AgentOrchestrator()
    orch.register(profile_agent)
    orch.register(discovery_agent)
    orch.register(matching_agent, depends_on=["ProfileAnalysis", "JobDiscovery"])

    results = await orch.run_pipeline({"user_id": 1})
    for name, result in results.items():
        print(name, result.status)
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional

from job_hunter.agents.base import AgentResult, AgentStatus, BaseAgent

logger = logging.getLogger(__name__)


class CyclicDependencyError(Exception):
    """Raised when the agent dependency graph contains a cycle."""


class AgentOrchestrator:
    """
    Coordinates execution of multiple agents respecting dependency order.

    Agents are organised into *batches* via topological sort. Agents
    within the same batch have no mutual dependencies and are executed
    **concurrently** with ``asyncio.gather``.

    Attributes:
        agents:          Registered agent instances keyed by name.
        dependencies:    Forward dependency map  (agent → set of prerequisites).
        shared_context:  Mutable dict available to every agent.
        results:         Completed results keyed by agent name.
    """

    def __init__(self) -> None:
        self.agents: Dict[str, BaseAgent] = {}
        self.dependencies: Dict[str, set[str]] = defaultdict(set)
        self.shared_context: Dict[str, Any] = {}
        self.results: Dict[str, AgentResult] = {}
        self._run_id: Optional[str] = None

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(
        self,
        agent: BaseAgent,
        depends_on: Optional[List[str]] = None,
    ) -> None:
        """
        Register an agent with optional dependency declarations.

        Args:
            agent:      Agent instance (must have a unique ``name``).
            depends_on: List of agent names that must complete before
                        this agent can start.

        Raises:
            ValueError: If an agent with the same name is already registered.
        """
        if agent.name in self.agents:
            raise ValueError(f"Agent '{agent.name}' is already registered.")

        self.agents[agent.name] = agent
        if depends_on:
            self.dependencies[agent.name].update(depends_on)
        else:
            self.dependencies[agent.name]  # ensure key exists

        logger.info(
            "Registered agent '%s' (deps: %s)",
            agent.name,
            depends_on or "none",
        )

    # ------------------------------------------------------------------
    # Pipeline execution
    # ------------------------------------------------------------------

    async def run_pipeline(
        self,
        initial_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, AgentResult]:
        """
        Execute all registered agents respecting the dependency graph.

        Args:
            initial_context: Seed data merged into the shared context
                             before the first batch runs.

        Returns:
            Dict mapping agent names to their :class:`AgentResult`.

        Raises:
            CyclicDependencyError: If the dependency graph contains a cycle.
        """
        self._run_id = uuid.uuid4().hex[:12]
        self.shared_context = dict(initial_context or {})
        self.results = {}

        pipeline_start = time.perf_counter()
        logger.info(
            "═══ Pipeline %s started with %d agent(s) ═══",
            self._run_id, len(self.agents),
        )

        # 1. Build execution batches
        batches = self._topological_batches()
        logger.info("Execution plan: %d batch(es) → %s", len(batches), batches)

        # 2. Execute batch-by-batch
        for batch_idx, batch in enumerate(batches, 1):
            logger.info(
                "── Batch %d/%d: %s ──",
                batch_idx, len(batches), batch,
            )
            await self._execute_batch(batch)

        pipeline_elapsed = time.perf_counter() - pipeline_start
        succeeded = sum(1 for r in self.results.values() if r.succeeded)
        failed = sum(1 for r in self.results.values() if r.failed)

        logger.info(
            "═══ Pipeline %s finished in %.2fs — %d succeeded, %d failed ═══",
            self._run_id, pipeline_elapsed, succeeded, failed,
        )

        return self.results

    # ------------------------------------------------------------------
    # Batch execution
    # ------------------------------------------------------------------

    async def _execute_batch(self, agent_names: List[str]) -> None:
        """Run agents in a batch concurrently and merge results."""

        tasks = []
        for name in agent_names:
            agent = self.agents[name]
            # Check if dependencies succeeded
            if not self._deps_satisfied(name):
                logger.warning(
                    "[%s] Skipped — one or more dependencies failed.", name,
                )
                self.results[name] = AgentResult(
                    agent_name=name,
                    status=AgentStatus.CANCELLED,
                    error="Skipped due to dependency failure",
                )
                continue
            tasks.append(self._run_agent(agent))

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=False)

    async def _run_agent(self, agent: BaseAgent) -> None:
        """Run a single agent and store its result in shared context."""
        result = await agent.run(self.shared_context)
        self.results[agent.name] = result

        # Inject successful results into the shared context
        if result.succeeded and result.data is not None:
            self.shared_context[agent.name] = result.data
            logger.debug(
                "[%s] Result injected into shared context.", agent.name,
            )

    # ------------------------------------------------------------------
    # Dependency helpers
    # ------------------------------------------------------------------

    def _deps_satisfied(self, agent_name: str) -> bool:
        """Return True if all dependencies of *agent_name* completed OK."""
        for dep in self.dependencies[agent_name]:
            dep_result = self.results.get(dep)
            if dep_result is None or not dep_result.succeeded:
                return False
        return True

    def _topological_batches(self) -> List[List[str]]:
        """
        Return a list of batches (each batch is a list of agent names)
        using Kahn's algorithm.  Agents in the same batch are independent
        and can be run in parallel.

        Raises:
            CyclicDependencyError: If a cycle is detected.
        """
        # Build in-degree map
        in_degree: Dict[str, int] = {name: 0 for name in self.agents}
        reverse: Dict[str, list[str]] = defaultdict(list)

        for agent_name, deps in self.dependencies.items():
            for dep in deps:
                if dep not in self.agents:
                    raise ValueError(
                        f"Agent '{agent_name}' depends on '{dep}', "
                        "which is not registered."
                    )
                in_degree[agent_name] += 1
                reverse[dep].append(agent_name)

        # Seed the queue with zero in-degree nodes
        queue: deque[str] = deque(
            name for name, deg in in_degree.items() if deg == 0
        )

        batches: List[List[str]] = []
        processed = 0

        while queue:
            # All items currently in the queue can run in parallel
            batch = list(queue)
            queue.clear()
            batches.append(batch)
            processed += len(batch)

            for name in batch:
                for successor in reverse[name]:
                    in_degree[successor] -= 1
                    if in_degree[successor] == 0:
                        queue.append(successor)

        if processed != len(self.agents):
            remaining = [n for n, d in in_degree.items() if d > 0]
            raise CyclicDependencyError(
                f"Cyclic dependency detected among: {remaining}"
            )

        return batches

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def get_execution_summary(self) -> Dict[str, Any]:
        """Return a JSON-serialisable summary of the last pipeline run."""
        return {
            "run_id": self._run_id,
            "agents": {
                name: {
                    "status": r.status.value,
                    "execution_time": round(r.execution_time, 3),
                    "error": r.error,
                }
                for name, r in self.results.items()
            },
            "total_agents": len(self.agents),
            "succeeded": sum(1 for r in self.results.values() if r.succeeded),
            "failed": sum(1 for r in self.results.values() if r.failed),
        }

    def __repr__(self) -> str:
        return (
            f"<AgentOrchestrator(agents={list(self.agents.keys())}, "
            f"run_id={self._run_id})>"
        )
