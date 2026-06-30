import asyncio
import json
from datetime import datetime
from typing import Optional
from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[int, list[WebSocket]] = {}  # room_id -> [websockets]

    async def connect(self, websocket: WebSocket, room_id: int, user_id: int):
        """Register a WebSocket connection (caller must accept() first)"""
        if room_id not in self.active_connections:
            self.active_connections[room_id] = []
        # Store user_id on websocket
        websocket.state.user_id = user_id
        self.active_connections[room_id].append(websocket)

    def disconnect(self, websocket: WebSocket, room_id: int):
        if room_id in self.active_connections:
            if websocket in self.active_connections[room_id]:
                self.active_connections[room_id].remove(websocket)
            if not self.active_connections[room_id]:
                del self.active_connections[room_id]

    async def broadcast(self, room_id: int, message: dict):
        if room_id not in self.active_connections:
            return
        dead_connections = []
        for connection in self.active_connections[room_id]:
            try:
                await connection.send_json(message)
            except:
                dead_connections.append(connection)
        for dead in dead_connections:
            self.active_connections[room_id].remove(dead)

    async def send_personal(self, websocket: WebSocket, message: dict):
        await websocket.send_json(message)

    def is_user_in_room(self, room_id: int, user_id: int) -> bool:
        conns = self.active_connections.get(room_id) or []
        return any(getattr(c.state, "user_id", None) == user_id for c in conns)


manager = ConnectionManager()
