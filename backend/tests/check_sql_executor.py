"""SQL 执行器单元测试。"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.sql_executor import SqlValidationError, validate_sql, execute_readonly_sql
from app.db.database import async_session_factory
from app.models.models import DwdJobPost
from datetime import date


def check(name, cond, detail=""):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return cond


async def seed():
    async with async_session_factory() as db:
        db.add(DwdJobPost(title="测试岗位", company="测试公司", city="成都", category="测试", publish_date=date.today()))
        await db.commit()


async def main():
    sql = validate_sql("SELECT city, COUNT(id) AS count FROM dwd_job_posts GROUP BY city LIMIT 10")
    check("validate 合法 SELECT", "dwd_job_posts" in sql)

    try:
        validate_sql("DELETE FROM dwd_job_posts")
        check("validate 拒绝 DELETE", False)
    except SqlValidationError:
        check("validate 拒绝 DELETE", True)

    try:
        validate_sql("SELECT * FROM users")
        check("validate 拒绝非白名单表", False)
    except SqlValidationError:
        check("validate 拒绝非白名单表", True)

    sql2 = validate_sql("SELECT city FROM dwd_job_posts")
    check("validate 自动补 LIMIT", "LIMIT" in sql2.upper())

    await seed()
    async with async_session_factory() as db:
        cols, rows = await execute_readonly_sql(db, "SELECT city FROM dwd_job_posts LIMIT 5")
        check("execute 只读查询", cols == ["city"] and len(rows) >= 1, f"rows={len(rows)}")


if __name__ == "__main__":
    os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./_sql_test.db")
    asyncio.run(main())
