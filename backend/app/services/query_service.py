"""智能问数服务 — LLM Text-to-SQL + 规则兜底 + 结果解释。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai.llm_service import llm_service
from ..models.models import DwdJobPost, DwsSourceDailyStats
from .sql_executor import SCHEMA_INFO, SqlValidationError, execute_readonly_sql


def infer_chart_type(columns: list[str], rows: list[dict[str, Any]]) -> str:
    cols = {c.lower() for c in columns}
    if cols & {"stat_date", "date"} and len(rows) > 1:
        return "line"
    if ("city" in cols or "category" in cols) and "count" in cols:
        return "bar"
    if ("city" in cols or "category" in cols) and "job_count" in cols:
        return "bar"
    return "table"


def _template_explanation(question: str, row_count: int, chart_type: str) -> str:
    kind = {"bar": "柱状图", "line": "折线图", "table": "表格"}.get(chart_type, "表格")
    return f"针对「{question}」共查询到 {row_count} 条结果，建议使用{kind}查看。"


async def _explain_with_llm(question: str, sql: str, columns: list[str], rows: list[dict[str, Any]]) -> str:
    preview = rows[:5]
    prompt = (
        "你是就业数据分析师。根据用户问题、执行的 SQL 和查询结果预览，"
        "用 1-3 句中文解释数据含义，不要编造不存在的数据。\n\n"
        f"用户问题：{question}\n"
        f"SQL：{sql}\n"
        f"列：{', '.join(columns)}\n"
        f"结果预览（前5行）：{preview}\n"
        f"总行数：{len(rows)}"
    )
    reply = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        source="query",
    )
    if reply.startswith("AI服务") or reply.startswith("暂不支持"):
        return _template_explanation(question, len(rows), infer_chart_type(columns, rows))
    return reply.strip()


async def _run_rule_based_query(db: AsyncSession, question: str) -> dict[str, Any]:
    """规则映射兜底（无 LLM 或 LLM 失败时使用）。"""
    q = question.strip()
    q_lower = q.lower()

    if any(word in q for word in ("城市", "地区", "地域", "哪里", "分布")) or any(
        word in q_lower for word in ("city", "region", "distribution")
    ):
        stmt = (
            select(DwdJobPost.city.label("city"), func.count(DwdJobPost.id).label("count"))
            .where(DwdJobPost.city != "")
            .group_by(DwdJobPost.city)
            .order_by(func.count(DwdJobPost.id).desc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [{"city": r.city or "未知", "count": r.count} for r in result.all()]
        return {
            "generated_sql": (
                "SELECT city, COUNT(id) AS count FROM dwd_job_posts "
                "WHERE city <> '' GROUP BY city ORDER BY count DESC LIMIT 50"
            ),
            "columns": ["city", "count"],
            "rows": rows,
            "chart_type": "bar",
            "explanation": f"按城市统计到 {len(rows)} 组岗位分布，数量越高表示该城市样本中岗位供给越集中。",
            "query_mode": "rule",
        }

    if any(word in q for word in ("薪资", "工资", "最高", "高薪")) or any(
        word in q_lower for word in ("salary", "pay", "highest")
    ):
        stmt = (
            select(
                DwdJobPost.title,
                DwdJobPost.company,
                DwdJobPost.city,
                DwdJobPost.salary_min,
                DwdJobPost.salary_max,
            )
            .order_by(DwdJobPost.salary_max.desc(), DwdJobPost.salary_min.desc())
            .limit(10)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "title": r.title,
                "company": r.company,
                "city": r.city,
                "salary_min": r.salary_min,
                "salary_max": r.salary_max,
            }
            for r in result.all()
        ]
        return {
            "generated_sql": (
                "SELECT title, company, city, salary_min, salary_max FROM dwd_job_posts "
                "ORDER BY salary_max DESC, salary_min DESC LIMIT 10"
            ),
            "columns": ["title", "company", "city", "salary_min", "salary_max"],
            "rows": rows,
            "chart_type": "table",
            "explanation": "已按最高薪资和最低薪资倒序筛选岗位，适合用于查看样本中的高薪岗位。",
            "query_mode": "rule",
        }

    if any(word in q for word in ("趋势", "最近", "近7天", "近一周", "本周", "30天")) or any(
        word in q_lower for word in ("trend", "recent", "week", "month")
    ):
        days = 30 if "30" in q or "月" in q else 7
        start_date = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
        stmt = (
            select(
                DwsSourceDailyStats.stat_date,
                func.sum(DwsSourceDailyStats.success_count).label("success"),
                func.sum(DwsSourceDailyStats.fail_count).label("fail"),
                func.sum(DwsSourceDailyStats.new_records).label("new_records"),
            )
            .where(DwsSourceDailyStats.stat_date >= start_date)
            .group_by(DwsSourceDailyStats.stat_date)
            .order_by(DwsSourceDailyStats.stat_date.asc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "date": r.stat_date.isoformat() if r.stat_date else "",
                "success": int(r.success or 0),
                "fail": int(r.fail or 0),
                "new_records": int(r.new_records or 0),
            }
            for r in result.all()
        ]
        return {
            "generated_sql": (
                "SELECT stat_date, SUM(success_count), SUM(fail_count), SUM(new_records) "
                "FROM dws_source_daily_stats WHERE stat_date >= :start_date "
                "GROUP BY stat_date ORDER BY stat_date ASC LIMIT 50"
            ),
            "columns": ["date", "success", "fail", "new_records"],
            "rows": rows,
            "chart_type": "line",
            "explanation": f"已汇总最近 {days} 天采集趋势，可用于观察采集稳定性和新增数据变化。",
            "query_mode": "rule",
        }

    keyword = q.replace("岗位", "").replace("招聘", "").strip()
    stmt = (
        select(DwdJobPost.title, DwdJobPost.company, DwdJobPost.city, DwdJobPost.category)
        .where(DwdJobPost.title.like(f"%{keyword}%") if keyword else DwdJobPost.id > 0)
        .order_by(DwdJobPost.created_at.desc())
        .limit(50)
    )
    result = await db.execute(stmt)
    rows = [
        {"title": r.title, "company": r.company, "city": r.city, "category": r.category}
        for r in result.all()
    ]
    return {
        "generated_sql": (
            "SELECT title, company, city, category FROM dwd_job_posts "
            "WHERE title LIKE :keyword ORDER BY created_at DESC LIMIT 50"
        ),
        "columns": ["title", "company", "city", "category"],
        "rows": rows,
        "chart_type": "table",
        "explanation": f"已按关键词「{keyword or '全部'}」检索最近岗位，最多返回 50 条。",
        "query_mode": "rule",
    }


async def _run_llm_query(db: AsyncSession, question: str) -> dict[str, Any]:
    """LLM 生成 SQL → 校验执行 → LLM 解释。"""
    from .sql_executor import validate_sql

    raw_sql = await llm_service.text_to_sql(question, SCHEMA_INFO)
    sql = validate_sql(raw_sql)
    columns, rows = await execute_readonly_sql(db, sql)
    chart_type = infer_chart_type(columns, rows)
    explanation = await _explain_with_llm(question, sql, columns, rows)
    return {
        "generated_sql": sql,
        "columns": columns,
        "rows": rows,
        "chart_type": chart_type,
        "explanation": explanation,
        "query_mode": "llm",
    }


async def run_data_query(db: AsyncSession, question: str) -> dict[str, Any]:
    """智能问数入口：优先 LLM Text-to-SQL，失败则规则兜底。"""
    async def with_rag(data: dict[str, Any]) -> dict[str, Any]:
        from .knowledge_index_service import search_knowledge

        rows = data.get("rows") or []
        wants_policy = any(word in question for word in ("政策", "资讯", "补贴", "文件", "公告", "公示", "知识库"))
        if rows and not wants_policy:
            data["rag_hits"] = []
            data["rag_fallback_used"] = False
            return data
        hits = await search_knowledge(
            db,
            question,
            top_k=5,
            source_types=["job", "article", "ods", "user_event"],
        )
        data["rag_hits"] = hits
        data["rag_fallback_used"] = bool(hits) and (not rows or wants_policy)
        if data["rag_fallback_used"]:
            reason = "结构化问数没有查到结果" if not rows else "该问题同时适合参考知识库内容"
            data["explanation"] = (
                f"{data.get('explanation') or ''}\n\n{reason}，已补充 RAG 知识库命中供参考。"
            ).strip()
        return data

    if llm_service.is_provider_ready():
        if llm_service._active_provider() == "ollama":
            status = await llm_service.check_ollama_status()
            if not status.get("online"):
                return await with_rag(await _run_rule_based_query(db, question))
        try:
            return await with_rag(await _run_llm_query(db, question))
        except (SqlValidationError, Exception):
            pass
    return await with_rag(await _run_rule_based_query(db, question))
