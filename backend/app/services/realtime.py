"""Real-time tracking event hub supporting WebSockets and Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


class RealtimeTrackingHub:
    """Thread-safe pub/sub broker routing tracking events to authorized subscribers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ws_subscribers: dict[int, set[tuple[WebSocket, asyncio.AbstractEventLoop]]] = defaultdict(set)
        self._sse_subscribers: dict[int, set[tuple[asyncio.Queue[str], asyncio.AbstractEventLoop]]] = defaultdict(set)
        self._authority_ws: set[tuple[WebSocket, asyncio.AbstractEventLoop]] = set()
        self._authority_sse: set[tuple[asyncio.Queue[str], asyncio.AbstractEventLoop]] = set()

    def register_ws(self, user_id: int, role: str, ws: WebSocket, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._ws_subscribers[user_id].add((ws, loop))
            if role in ("officer", "supervisor", "admin"):
                self._authority_ws.add((ws, loop))

    def unregister_ws(self, user_id: int, role: str, ws: WebSocket, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._ws_subscribers[user_id].discard((ws, loop))
            self._authority_ws.discard((ws, loop))

    def register_sse(self, user_id: int, role: str, loop: asyncio.AbstractEventLoop) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        with self._lock:
            self._sse_subscribers[user_id].add((q, loop))
            if role in ("officer", "supervisor", "admin"):
                self._authority_sse.add((q, loop))
        return q

    def unregister_sse(self, user_id: int, q: asyncio.Queue[str], loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._sse_subscribers[user_id].discard((q, loop))
            self._authority_sse.discard((q, loop))

    def publish(
        self,
        *,
        event_type: str,
        complaint_id: int | None = None,
        incident_id: int | None = None,
        citizen_user_id: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        safe_payload = payload or {}
        event_id = uuid.uuid4().hex[:16]
        dedup_key = f"{event_type}:{complaint_id}:{incident_id}:{safe_payload.get('status', '')}:{safe_payload.get('incident_status', '')}:{safe_payload.get('action', '')}"
        message = json.dumps({
            "event_id": event_id,
            "dedup_key": dedup_key,
            "type": event_type,
            "complaint_id": complaint_id,
            "incident_id": incident_id,
            "payload": safe_payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        with self._lock:
            ws_targets = set(self._authority_ws)
            sse_targets = set(self._authority_sse)
            if citizen_user_id is not None:
                ws_targets |= self._ws_subscribers.get(citizen_user_id, set())
                sse_targets |= self._sse_subscribers.get(citizen_user_id, set())

        for ws, loop in ws_targets:
            if loop.is_closed():
                continue
            try:
                asyncio.run_coroutine_threadsafe(ws.send_text(message), loop)
            except Exception:
                pass

        for q, loop in sse_targets:
            if loop.is_closed():
                continue
            try:
                loop.call_soon_threadsafe(self._safe_put, q, message)
            except Exception:
                pass

    @staticmethod
    def _safe_put(q: asyncio.Queue[str], msg: str) -> None:
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:
            pass


tracking_hub = RealtimeTrackingHub()
