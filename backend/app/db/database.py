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


async def init_db():
    """创建所有表，并补齐新增列"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_columns)
        try:
            from migrations.migrate import run_migrations

            await conn.run_sync(run_migrations)
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] migrations skipped: {exc}")


async def close_db():
    await engine.dispose()
