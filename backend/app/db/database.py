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
        try:
            from migrations.migrate import run_migrations

            await conn.run_sync(run_migrations)
        except Exception as exc:  # noqa: BLE001
            print(f"[init_db] migrations skipped: {exc}")


async def close_db():
    await engine.dispose()
