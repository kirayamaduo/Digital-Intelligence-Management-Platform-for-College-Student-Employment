"""数据库连接与异步会话管理"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from ..core.config import settings

from sqlalchemy import event
from sqlalchemy.engine import Engine

_is_sqlite = "sqlite" in settings.db_url

if _is_sqlite:
    engine = create_async_engine(
        settings.db_url,
        echo=settings.DEBUG,
    )
else:
    engine = create_async_engine(
        settings.db_url,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

# Enable WAL mode for SQLite for better concurrent performance
if _is_sqlite:
    @event.listens_for(Engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


def _ensure_columns(sync_conn):
    """轻量级在线迁移：为已存在的表补齐新增列。

    init_db 使用 create_all 只能新建缺失的「表」，无法为既有表添加新「列」。
    此处用 inspector 检测并按需 ALTER，兼容 SQLite 与 MySQL，避免要求手工迁移。
    """
    from sqlalchemy import inspect as sa_inspect, text

    insp = sa_inspect(sync_conn)
    try:
        user_cols = {c["name"] for c in insp.get_columns("users")}
    except Exception:
        return
    if "skills" not in user_cols:
        try:
            sync_conn.execute(text("ALTER TABLE users ADD COLUMN skills JSON"))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add users.skills 跳过: {exc}")
    if "avatar" not in user_cols:
        try:
            sync_conn.execute(text("ALTER TABLE users ADD COLUMN avatar VARCHAR(500) DEFAULT ''"))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add users.avatar 跳过: {exc}")
    if "auth_revision" not in user_cols:
        try:
            sync_conn.execute(text(
                "ALTER TABLE users ADD COLUMN auth_revision INTEGER NOT NULL DEFAULT 0"
            ))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add users.auth_revision 跳过: {exc}")

    # chat_messages：发图 / 撤回 / 引用回复 所需列
    try:
        chat_msg_cols = {c["name"] for c in insp.get_columns("chat_messages")}
    except Exception:
        chat_msg_cols = set()
    if chat_msg_cols:
        chat_msg_additions = {
            "message_type": "VARCHAR(20) DEFAULT 'text'",
            "attachment_url": "VARCHAR(500) DEFAULT ''",
            "attachment_name": "VARCHAR(255) DEFAULT ''",
            "attachment_size": "INTEGER DEFAULT 0",
            "reply_to_id": "INTEGER",
            "is_recalled": "BOOLEAN DEFAULT 0",
            "recalled_at": "DATETIME",
            "hidden_at": "DATETIME",
            "hidden_reason": "VARCHAR(30)",
        }
        for col, ddl in chat_msg_additions.items():
            if col not in chat_msg_cols:
                try:
                    sync_conn.execute(text(f"ALTER TABLE chat_messages ADD COLUMN {col} {ddl}"))
                except Exception as exc:  # noqa: BLE001
                    print(f"[init_db] add chat_messages.{col} 跳过: {exc}")

    # chat_rooms：群公告
    try:
        room_cols = {c["name"] for c in insp.get_columns("chat_rooms")}
    except Exception:
        room_cols = set()
    if room_cols and "announcement" not in room_cols:
        try:
            sync_conn.execute(text("ALTER TABLE chat_rooms ADD COLUMN announcement VARCHAR(1000) DEFAULT ''"))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add chat_rooms.announcement 跳过: {exc}")

    # friendships：好友备注名（各自视角独立）
    try:
        friendship_cols = {c["name"] for c in insp.get_columns("friendships")}
    except Exception:
        friendship_cols = set()
    if friendship_cols:
        for col in ("from_remark", "to_remark"):
            if col not in friendship_cols:
                try:
                    sync_conn.execute(text(f"ALTER TABLE friendships ADD COLUMN {col} VARCHAR(50) DEFAULT ''"))
                except Exception as exc:  # noqa: BLE001
                    print(f"[init_db] add friendships.{col} 跳过: {exc}")

    # resumes.content：灵活结构化简历内容（JSON 文本）
    try:
        resume_cols = {c["name"] for c in insp.get_columns("resumes")}
    except Exception:
        resume_cols = set()
    if resume_cols and "content" not in resume_cols:
        try:
            sync_conn.execute(text("ALTER TABLE resumes ADD COLUMN content TEXT"))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add resumes.content 跳过: {exc}")

    # moderation_records：审核时间戳（moderation.py 早于模型加上该列前就在读写它）
    try:
        moderation_cols = {c["name"] for c in insp.get_columns("moderation_records")}
    except Exception:
        moderation_cols = set()
    if moderation_cols and "reviewed_at" not in moderation_cols:
        try:
            sync_conn.execute(text("ALTER TABLE moderation_records ADD COLUMN reviewed_at DATETIME"))
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] add moderation_records.reviewed_at 跳过: {exc}")

    # knowledge_chunks：旧版本表结构（doc_title/source）升级到新模型所需列。
    # 旧 DB 的该表由更早的 create_all 建立，001 迁移因「表已存在」跳过未升级。
    try:
        kc_cols = {c["name"] for c in insp.get_columns("knowledge_chunks")}
    except Exception:
        kc_cols = set()
    if kc_cols:
        kc_additions = {
            "title": "VARCHAR(300) DEFAULT ''",
            "source_url": "VARCHAR(500) DEFAULT ''",
            "content_hash": "VARCHAR(64) DEFAULT ''",
            "metadata": "JSON",
            "indexed_at": "DATETIME",
            "updated_at": "DATETIME",
        }
        for col, ddl in kc_additions.items():
            if col not in kc_cols:
                try:
                    sync_conn.execute(text(f"ALTER TABLE knowledge_chunks ADD COLUMN {col} {ddl}"))
                except Exception as exc:  # noqa: BLE001
                    print(f"[init_db] add knowledge_chunks.{col} 跳过: {exc}")
        # 把旧列 doc_title 的值回填到新列 title
        if "doc_title" in kc_cols and "title" not in kc_cols:
            try:
                sync_conn.execute(text(
                    "UPDATE knowledge_chunks SET title = doc_title "
                    "WHERE (title IS NULL OR title = '') AND doc_title IS NOT NULL"
                ))
            except Exception as exc:  # noqa: BLE001
                print(f"[init_db] backfill knowledge_chunks.title 跳过: {exc}")


async def init_db():
    """创建所有表，并补齐新增列"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
        # 迁移失败必须阻断应用启动；吞掉异常会让 systemd 显示运行但实际
        # schema 不完整，也会绕过部署阶段的自动回滚。
        from migrations.migrate import run_migrations

        await conn.run_sync(run_migrations)


async def close_db():
    await engine.dispose()
