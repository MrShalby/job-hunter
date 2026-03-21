"""
job_hunter.agents.communication
--------------------------------
Redis-backed message bus for inter-agent communication.

Provides:
    - Pub/Sub channels for real-time agent events
    - Key-value context sharing across agent boundaries
    - Event history for debugging / audit

Falls back gracefully when Redis is unavailable (logs a warning
and operates as a no-op) so agents can run in standalone mode.

Usage::

    bus = MessageBus(redis_url="redis://localhost:6379")
    await bus.connect()

    # Publish an event
    await bus.publish("agent.started", {"agent": "ProfileAnalysis"})

    # Subscribe (background listener)
    async def handler(channel: str, data: dict):
        print(f"Got {channel}: {data}")

    await bus.subscribe("agent.*", handler)

    # Share context
    await bus.set_context("ProfileAnalysis", {"skills": ["Python"]})
    ctx = await bus.get_context("ProfileAnalysis")

    await bus.disconnect()
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Dict, List, Optional

logger = logging.getLogger(__name__)

# Type alias for subscription callbacks
EventHandler = Callable[[str, Dict[str, Any]], Coroutine[Any, Any, None]]


class MessageBus:
    """
    Async Redis-backed pub/sub message bus for agent communication.

    All messages are JSON-serialised with a timestamp envelope::

        {
            "timestamp": "2026-03-17T22:30:00+00:00",
            "channel": "agent.completed",
            "payload": { ... }
        }

    Args:
        redis_url: Redis connection string (default ``redis://localhost:6379``).
        prefix:    Key prefix for context storage (default ``jobhunter:``).
    """

    def __init__(
        self,
        redis_url: str = "redis://localhost:6379",
        prefix: str = "jobhunter:",
    ) -> None:
        self._redis_url = redis_url
        self._prefix = prefix
        self._redis: Any = None  # redis.asyncio.Redis
        self._pubsub: Any = None
        self._listeners: Dict[str, List[EventHandler]] = {}
        self._listener_task: Optional[asyncio.Task[None]] = None
        self._connected = False

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """
        Establish connection to Redis.

        If Redis is unreachable the bus enters a degraded (no-op) mode
        and logs a warning — agents can still function without it.
        """
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(
                self._redis_url,
                decode_responses=True,
                max_connections=20,
            )
            await self._redis.ping()
            self._pubsub = self._redis.pubsub()
            self._connected = True
            logger.info("MessageBus connected to Redis at %s", self._redis_url)
        except Exception as exc:
            self._connected = False
            logger.warning(
                "MessageBus could not connect to Redis (%s). "
                "Running in degraded (no-op) mode: %s",
                self._redis_url,
                exc,
            )

    async def disconnect(self) -> None:
        """Cleanly shut down the Redis connection and listener task."""
        if self._listener_task and not self._listener_task.done():
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass

        if self._pubsub:
            await self._pubsub.unsubscribe()
            await self._pubsub.close()

        if self._redis:
            await self._redis.close()

        self._connected = False
        logger.info("MessageBus disconnected.")

    # ------------------------------------------------------------------
    # Pub/Sub
    # ------------------------------------------------------------------

    async def publish(self, channel: str, payload: Dict[str, Any]) -> None:
        """
        Publish a message to a channel.

        Args:
            channel: Dot-separated channel name (e.g. ``agent.completed``).
            payload: Arbitrary JSON-serialisable data.
        """
        if not self._connected:
            logger.debug("MessageBus not connected — publish skipped for '%s'", channel)
            return

        envelope = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "channel": channel,
            "payload": payload,
        }

        try:
            full_channel = f"{self._prefix}{channel}"
            await self._redis.publish(full_channel, json.dumps(envelope))
            logger.debug("Published to '%s': %s", full_channel, payload)
        except Exception as exc:
            logger.error("Failed to publish to '%s': %s", channel, exc)

    async def subscribe(self, pattern: str, handler: EventHandler) -> None:
        """
        Register a handler for messages matching *pattern*.

        Patterns support Redis glob syntax (e.g. ``agent.*``).

        Args:
            pattern: Channel pattern to subscribe to.
            handler: Async callable ``(channel, data) -> None``.
        """
        if pattern not in self._listeners:
            self._listeners[pattern] = []
        self._listeners[pattern].append(handler)

        if not self._connected:
            logger.debug(
                "MessageBus not connected — subscription for '%s' deferred.",
                pattern,
            )
            return

        full_pattern = f"{self._prefix}{pattern}"
        await self._pubsub.psubscribe(full_pattern)

        # Start the listener loop if not already running
        if self._listener_task is None or self._listener_task.done():
            self._listener_task = asyncio.create_task(self._listener_loop())

        logger.info("Subscribed to pattern '%s'", pattern)

    async def _listener_loop(self) -> None:
        """Background task that dispatches incoming messages to handlers."""
        try:
            async for message in self._pubsub.listen():
                if message["type"] not in ("pmessage", "message"):
                    continue

                try:
                    data = json.loads(message["data"])
                    channel = data.get("channel", "")
                    payload = data.get("payload", {})

                    for pattern, handlers in self._listeners.items():
                        # Simple glob match — Redis already filtered
                        for handler in handlers:
                            try:
                                await handler(channel, payload)
                            except Exception as exc:
                                logger.error(
                                    "Handler error on '%s': %s", channel, exc
                                )
                except json.JSONDecodeError:
                    logger.warning("Non-JSON message received: %s", message)
        except asyncio.CancelledError:
            pass

    # ------------------------------------------------------------------
    # Key-value context sharing
    # ------------------------------------------------------------------

    async def set_context(
        self,
        key: str,
        value: Dict[str, Any],
        ttl: int = 3600,
    ) -> None:
        """
        Store agent context in Redis with an expiry.

        Args:
            key:   Context key (e.g. agent name).
            value: JSON-serialisable data to store.
            ttl:   Time-to-live in seconds (default 1 hour).
        """
        if not self._connected:
            return

        try:
            full_key = f"{self._prefix}ctx:{key}"
            await self._redis.set(full_key, json.dumps(value), ex=ttl)
            logger.debug("Context saved: '%s'", full_key)
        except Exception as exc:
            logger.error("Failed to set context '%s': %s", key, exc)

    async def get_context(self, key: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve agent context from Redis.

        Returns:
            Parsed dict, or ``None`` if key is missing or bus disconnected.
        """
        if not self._connected:
            return None

        try:
            full_key = f"{self._prefix}ctx:{key}"
            raw = await self._redis.get(full_key)
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.error("Failed to get context '%s': %s", key, exc)

        return None

    # ------------------------------------------------------------------
    # Event history (most recent N events stored in a Redis list)
    # ------------------------------------------------------------------

    async def push_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Append an event to the history list (capped at 1000 entries)."""
        if not self._connected:
            return

        try:
            list_key = f"{self._prefix}events"
            entry = json.dumps({
                "type": event_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": data,
            })
            await self._redis.lpush(list_key, entry)
            await self._redis.ltrim(list_key, 0, 999)
        except Exception as exc:
            logger.error("Failed to push event: %s", exc)

    async def get_event_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return the most recent *limit* events."""
        if not self._connected:
            return []

        try:
            list_key = f"{self._prefix}events"
            raw_items = await self._redis.lrange(list_key, 0, limit - 1)
            return [json.loads(item) for item in raw_items]
        except Exception as exc:
            logger.error("Failed to read event history: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        """True when the Redis connection is active."""
        return self._connected

    def __repr__(self) -> str:
        status = "connected" if self._connected else "disconnected"
        return f"<MessageBus(url='{self._redis_url}', status={status})>"
