"""受控只读 SQL 执行器 — 智能问数安全层。

只允许 SELECT，表白名单，自动 LIMIT，禁止多语句与危险关键字。
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ALLOWED_TABLES = frozenset({
    "dwd_job_posts",
    "dwd_career_articles",
    "dws_source_daily_stats",
    "dws_location_stats",
})

FORBIDDEN_KEYWORDS = (
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "replace", "attach", "detach", "pragma", "vacuum", "reindex",
    "grant", "revoke", "exec", "execute", "into", "union",
)

TABLE_PATTERN = re.compile(
    r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)",
    re.IGNORECASE,
)
LIMIT_PATTERN = re.compile(r"\blimit\s+\d+", re.IGNORECASE)
CODE_BLOCK_PATTERN = re.compile(r"```(?:sql)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)


class SqlValidationError(ValueError):
    pass


def _normalize_sql(raw: str) -> str:
    sql = (raw or "").strip()
    if not sql:
        raise SqlValidationError("SQL 为空")
    block = CODE_BLOCK_PATTERN.search(sql)
    if block:
        sql = block.group(1).strip()
    # 去掉单行注释
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    sql = sql.strip().rstrip(";")
    if ";" in sql:
        raise SqlValidationError("不允许执行多条 SQL 语句")
    return sql


def validate_sql(raw: str) -> str:
    """校验并规范化 SQL，必要时补 LIMIT。"""
    sql = _normalize_sql(raw)
    lower = sql.lower()
    if not lower.startswith("select"):
        raise SqlValidationError("仅允许 SELECT 只读查询")
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", lower):
            raise SqlValidationError(f"SQL 包含禁止关键字: {kw.upper()}")
    tables = {m.group(1).lower() for m in TABLE_PATTERN.finditer(sql)}
    if not tables:
        raise SqlValidationError("未识别到可查询的数据表")
    unknown = tables - ALLOWED_TABLES
    if unknown:
        raise SqlValidationError(f"不允许访问表: {', '.join(sorted(unknown))}")
    if not LIMIT_PATTERN.search(sql):
        sql = f"{sql} LIMIT 50"
    return sql


def _serialize_value(val: Any) -> Any:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if isinstance(val, (int, float, str, bool)):
        return val
    return str(val)


async def execute_readonly_sql(db: AsyncSession, raw_sql: str) -> tuple[list[str], list[dict[str, Any]]]:
    """校验并执行只读 SQL，返回 (columns, rows)。"""
    sql = validate_sql(raw_sql)
    result = await db.execute(text(sql))
    columns = list(result.keys())
    rows = [{col: _serialize_value(row[i]) for i, col in enumerate(columns)} for row in result.fetchall()]
    return columns, rows


SCHEMA_INFO = """
dwd_job_posts（岗位明细）:
  id INTEGER, title TEXT, company TEXT, salary_min REAL, salary_max REAL,
  city TEXT, district TEXT, education TEXT, experience TEXT, category TEXT,
  description TEXT, source TEXT, source_url TEXT, publish_date DATE, created_at DATETIME

dwd_career_articles（政策/就业资讯）:
  id INTEGER, title TEXT, summary TEXT, content TEXT, source TEXT,
  source_url TEXT, publish_date DATE, tags JSON, created_at DATETIME

dws_source_daily_stats（按天采集统计）:
  id INTEGER, stat_date DATE, source_id INTEGER, source_name TEXT,
  success_count INTEGER, fail_count INTEGER, new_records INTEGER, created_at DATETIME

dws_location_stats（地域岗位统计）:
  id INTEGER, stat_date DATE, city TEXT, job_count INTEGER,
  longitude REAL, latitude REAL, created_at DATETIME
""".strip()


def build_enriched_schema(stats: dict[str, list[str]], extra_hints: str = "") -> str:
    """Append live dimension values and query hints to the static Text-to-SQL schema."""
    parts = [SCHEMA_INFO, ""]
    if stats.get("categories"):
        parts.append(f"category 当前样本取值（含条数）：{', '.join(stats['categories'])}")
    if stats.get("cities"):
        parts.append(f"city 当前样本取值（含条数）：{', '.join(stats['cities'])}")
    if extra_hints:
        parts.append(extra_hints)
    return "\n".join(parts)
