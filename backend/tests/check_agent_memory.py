import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""Smoke test for LangChain agent memory and room-context injection."""
from __future__ import annotations

import asyncio
import os
import tempfile
from datetime import datetime, timezone

db_file = os.path.join(tempfile.gettempdir(), "careerplan_agent_memory_check.db")
if os.path.exists(db_file):
    os.remove(db_file)

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.replace(os.sep, '/')}"
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from app.ai.agent_memory_service import agent_memory_service  # noqa: E402
from app.db.database import async_session_factory, close_db, init_db  # noqa: E402
from app.models.models import Agent, ChatMessage, ChatRoom, ChatRoomMember, User, UserRole, UserStatus  # noqa: E402


async def main() -> int:
    await init_db()
    agent_memory_service.clear()

    async with async_session_factory() as session:
        user = User(
            username="memory_user",
            email="memory@example.com",
            hashed_password="x",
            nickname="记忆测试用户",
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
            major="软件工程",
            target_position="前端开发",
            target_city="成都",
            skills=["Vue", "TypeScript"],
        )
        agent = Agent(
            name="就业数据分析员",
            role_type="data_analyst",
            system_prompt="你是就业数据分析助手。",
            skills=["query_career_data"],
            status="active",
        )
        room = ChatRoom(name="成都前端求职圈", room_type="channel", is_active=True)
        session.add_all([user, agent, room])
        await session.flush()
        session.add(ChatRoomMember(room_id=room.id, user_id=user.id))
        session.add_all(
            [
                ChatMessage(
                    room_id=room.id,
                    user_id=user.id,
                    content="我刚才说想找成都 Vue 前端实习，最好能远程。",
                    created_at=datetime.now(timezone.utc),
                ),
                ChatMessage(
                    room_id=room.id,
                    user_id=user.id,
                    content="@就业数据分析员 帮我结合刚才群聊上下文分析一下",
                    created_at=datetime.now(timezone.utc),
                ),
            ]
        )
        await session.commit()
        await session.refresh(user)
        await session.refresh(agent)
        await session.refresh(room)

        context = await agent_memory_service.build_context(
            db=session,
            agent=agent,
            user_id=user.id,
            room_id=room.id,
        )
        assert "Vue" in context.room_context
        assert "最近群聊上下文" in context.system_prompt
        assert "用户画像信息" in context.system_prompt

        first = await agent_memory_service.chat_with_agent(
            db=session,
            agent=agent,
            user_id=user.id,
            message="请记住我优先看成都前端。",
            room_id=room.id,
        )
        second = await agent_memory_service.chat_with_agent(
            db=session,
            agent=agent,
            user_id=user.id,
            message="那我刚才优先看什么？",
            room_id=room.id,
        )
        assert first
        assert second

        memory_key = agent_memory_service._memory_key(
            agent_id=agent.id,
            user_id=user.id,
            room_id=room.id,
        )
        memory_messages = agent_memory_service._load_memory_messages(memory_key)
        assert len(memory_messages) >= 4

    await close_db()
    if os.path.exists(db_file):
        os.remove(db_file)
    print("agent memory smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
