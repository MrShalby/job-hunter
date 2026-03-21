"""
job_hunter.agents
-----------------
Multi-agent framework for the AI Job Hunting Agent.

Core exports:
    - BaseAgent, AgentStatus, AgentResult  (base primitives)
    - AgentOrchestrator                    (dependency-aware runner)
    - MessageBus                           (Redis-based communication)
"""

from job_hunter.agents.base import AgentResult, AgentStatus, BaseAgent
from job_hunter.agents.orchestrator import AgentOrchestrator
from job_hunter.agents.communication import MessageBus

__all__ = [
    "BaseAgent",
    "AgentStatus",
    "AgentResult",
    "AgentOrchestrator",
    "MessageBus",
]
