"""管理员本机转发代理：当服务器直连目标站点在网络层被屏蔽（network_unreachable）时，
把抓取任务转发给管理员本机运行的 relay_agent（见 tools/relay_agent/），用其真实出口 IP
发起请求。全过程只做「HTTP GET 转发」，不执行任意代码，也不涉及任何代理/翻墙服务。

与 ws_manager.ConnectionManager（聊天室多播）不同，这里是「请求-响应」语义：
request_fetch() 发出任务后要等待某个在线连接回传同一 request_id 的结果。
"""
from __future__ import annotations

import asyncio
import time
import uuid
from typing import Optional

from fastapi import WebSocket


class _AgentConnection:
    def __init__(self, websocket: WebSocket, agent_name: str, user_id: Optional[int]):
        self.websocket = websocket
        self.agent_name = agent_name or "未命名助手"
        self.user_id = user_id
        self.connected_at = time.time()
        self.last_seen_at = self.connected_at


class RelayRegistry:
    def __init__(self):
        self._connections: dict[str, _AgentConnection] = {}
        self._pending: dict[str, asyncio.Future] = {}

    def register(self, websocket: WebSocket, agent_name: str, user_id: Optional[int]) -> str:
        # Reconnecting the same helper must not leave two selectable registry
        # entries during the brief overlap between the new and old sockets.
        normalized_name = agent_name or "未命名助手"
        stale_ids = [
            existing_id
            for existing_id, connection in self._connections.items()
            if connection.user_id == user_id
            and connection.agent_name == normalized_name
        ]
        for existing_id in stale_ids:
            self._connections.pop(existing_id, None)
        conn_id = uuid.uuid4().hex
        self._connections[conn_id] = _AgentConnection(
            websocket,
            normalized_name,
            user_id,
        )
        return conn_id

    def unregister(self, conn_id: str) -> None:
        self._connections.pop(conn_id, None)

    def touch(self, conn_id: str) -> None:
        conn = self._connections.get(conn_id)
        if conn:
            conn.last_seen_at = time.time()

    def is_available(self) -> bool:
        return bool(self._connections)

    def resolve(self, request_id: str, payload: dict) -> bool:
        """助手回传 fetch_result 时调用；返回 True 表示确实有人在等这个结果。"""
        fut = self._pending.get(request_id)
        if fut is None or fut.done():
            return False
        fut.set_result(payload)
        return True

    def status(self) -> dict:
        now = time.time()
        return {
            "connected_count": len(self._connections),
            "connections": [
                {
                    "agent_name": c.agent_name,
                    "connected_seconds": round(now - c.connected_at, 1),
                    "last_seen_seconds": round(now - c.last_seen_at, 1),
                }
                for c in self._connections.values()
            ],
        }

    async def request_fetch(
        self,
        url: str,
        headers: Optional[dict] = None,
        cookies: Optional[dict] = None,
        timeout: float = 20.0,
    ) -> dict:
        """挑一个在线助手转发一次 GET 请求；无助手在线或超时都返回 available=False。"""
        if not self._connections:
            return {"available": False, "error": "没有在线的转发助手"}

        conn_id, conn = next(iter(self._connections.items()))
        request_id = uuid.uuid4().hex
        loop = asyncio.get_event_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[request_id] = fut
        try:
            await conn.websocket.send_json({
                "type": "fetch",
                "request_id": request_id,
                "url": url,
                "headers": headers or {},
                "cookies": cookies or {},
                "timeout": timeout,
            })
        except Exception as exc:  # noqa: BLE001
            self._pending.pop(request_id, None)
            self.unregister(conn_id)
            return {"available": False, "error": f"转发助手连接已失效：{exc}"}

        try:
            result = await asyncio.wait_for(fut, timeout=timeout + 5)
        except asyncio.TimeoutError:
            return {"available": True, "error": "转发助手响应超时"}
        finally:
            self._pending.pop(request_id, None)

        result["available"] = True
        return result


registry = RelayRegistry()
