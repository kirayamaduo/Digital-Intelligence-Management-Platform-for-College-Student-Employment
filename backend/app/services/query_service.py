"""智能问数服务 — 模板意图 + LLM Text-to-SQL + 零结果重试 + 规则兜底。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai.llm_service import llm_service
from ..models.models import DwdJobPost, DwsSourceDailyStats
from .query_intent import (
    QUERY_SQL_HINTS,
    extract_city,
    extract_direction,
    fetch_data_hints,
    fetch_schema_stats,
    is_avg_salary_question,
    is_category_distribution_question,
    is_city_category_count_question,
    is_empty_result,
    run_avg_salary_query,
    run_category_distribution_query,
)
from .knowledge_index_service import search_knowledge
from .sql_executor import SqlValidationError, build_enriched_schema, execute_readonly_sql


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


def _with_defaults(data: dict[str, Any]) -> dict[str, Any]:
    data.setdefault("match_mode", "exact")
    data.setdefault("match_note", "")
    data.setdefault("matched_count", len(data.get("rows") or []))
    data.setdefault("hints", None)
    data.setdefault("rag_hits", [])
    data.setdefault("rag_fallback_used", False)
    return data


def _knowledge_rows(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "title": item.get("title") or "知识片段",
            "source_type": item.get("source_type") or "",
            "score": item.get("score"),
            "content": (item.get("content") or "")[:220],
            "source_url": item.get("source_url") or "",
        }
        for item in hits
    ]


async def _attach_rag_fallback(db: AsyncSession, question: str, data: dict[str, Any]) -> dict[str, Any]:
    if data.get("rag_hits"):
        return _with_defaults(data)
    hits = await search_knowledge(
        db,
        question,
        top_k=5,
        source_types=["job", "article", "ods", "user_event"],
    )
    data["rag_hits"] = hits
    if is_empty_result(data.get("columns") or [], data.get("rows") or []) and hits:
        data.update({
            "generated_sql": data.get("generated_sql") or "-- SQL 无直接结果，已切换到知识库检索",
            "columns": ["title", "source_type", "score", "content", "source_url"],
            "rows": _knowledge_rows(hits),
            "chart_type": "table",
            "query_mode": "rag_fallback",
            "rag_fallback_used": True,
            "match_mode": "knowledge",
            "matched_count": len(hits),
            "match_note": "结构化问数没有直接命中，已自动改用知识库片段补充回答。",
            "explanation": "结构化数据暂未返回可用结果，系统已从岗位、政策、采集原文和用户事件知识库中检索到相关片段，供继续判断。",
        })
    return _with_defaults(data)


async def _explain_with_llm(
    question: str,
    sql: str,
    columns: list[str],
    rows: list[dict[str, Any]],
    *,
    match_note: str = "",
) -> str:
    preview = rows[:5]
    extra = f"\n匹配说明：{match_note}" if match_note else ""
    prompt = (
        "你是就业数据分析师。根据用户问题、执行的 SQL 和查询结果预览，"
        "用 1-3 句中文解释数据含义，不要编造不存在的数据。\n\n"
        f"用户问题：{question}\n"
        f"SQL：{sql}\n"
        f"列：{', '.join(columns)}\n"
        f"结果预览（前5行）：{preview}\n"
        f"总行数：{len(rows)}{extra}"
    )
    reply = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        source="query",
    )
    if reply.startswith("AI服务") or reply.startswith("暂不支持"):
        return _template_explanation(question, len(rows), infer_chart_type(columns, rows))
    return reply.strip()


async def _try_template_query(db: AsyncSession, question: str) -> tuple[dict[str, Any] | None, bool]:
    """常见意图走受控模板。返回 (结果, 是否命中意图)。"""
    q = question.strip()
    city = extract_city(q)
    direction = extract_direction(q)

    if is_avg_salary_question(q):
        return _with_defaults(await run_avg_salary_query(db, city=city, direction=direction)), True

    if is_city_category_count_question(q) or (
        is_category_distribution_question(q) and (city or "类别" in q or "分类" in q)
    ):
        return _with_defaults(await run_category_distribution_query(db, city=city)), True

    return None, False


async def _retry_relaxed_query(db: AsyncSession, question: str) -> dict[str, Any] | None:
    """LLM/规则返回空结果时，按解析出的城市与方向放宽重试。"""
    city = extract_city(question)
    direction = extract_direction(question)

    if is_avg_salary_question(question) or any(w in question for w in ("薪资", "工资")):
        data = await run_avg_salary_query(db, city=city, direction=direction, relaxed=True)
        if not is_empty_result(data["columns"], data["rows"]):
            return _with_defaults(data)

    if city and direction:
        data = await run_avg_salary_query(db, city=city, direction=direction, relaxed=True)
        if not is_empty_result(data["columns"], data["rows"]):
            return _with_defaults(data)

    if city:
        data = await run_category_distribution_query(db, city=city)
        if data["rows"]:
            data["match_mode"] = "relaxed"
            data["match_note"] = f"原查询无结果，已展示 {city} 各岗位类别分布供参考。"
            return _with_defaults(data)

    keyword = direction["term"] if direction else question.replace("岗位", "").replace("招聘", "").strip()[:20]
    if keyword:
        stmt = (
            select(
                DwdJobPost.title,
                DwdJobPost.company,
                DwdJobPost.city,
                DwdJobPost.category,
                DwdJobPost.salary_min,
                DwdJobPost.salary_max,
            )
            .where(
                DwdJobPost.title.like(f"%{keyword}%")
                | DwdJobPost.category.like(f"%{keyword}%")
                | (DwdJobPost.city.like(f"%{city}%") if city else DwdJobPost.id > 0)
            )
            .order_by(DwdJobPost.created_at.desc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "title": r.title,
                "company": r.company,
                "city": r.city,
                "category": r.category,
                "salary_min": r.salary_min,
                "salary_max": r.salary_max,
            }
            for r in result.all()
        ]
        if rows:
            return _with_defaults({
                "generated_sql": (
                    f"-- 放宽重试\nSELECT title, company, city, category, salary_min, salary_max "
                    f"FROM dwd_job_posts WHERE title LIKE '%{keyword}%' OR category LIKE '%{keyword}%' LIMIT 50"
                ),
                "columns": ["title", "company", "city", "category", "salary_min", "salary_max"],
                "rows": rows,
                "chart_type": "table",
                "explanation": f"原查询无精确匹配，已按关键词「{keyword}」放宽检索，共 {len(rows)} 条。",
                "query_mode": "relaxed",
                "match_mode": "relaxed",
                "match_note": f"已按关键词「{keyword}」放宽匹配。",
                "matched_count": len(rows),
            })

    return None


async def _attach_hints_if_empty(db: AsyncSession, question: str, data: dict[str, Any]) -> dict[str, Any]:
    if not is_empty_result(data.get("columns") or [], data.get("rows") or []):
        return await _attach_rag_fallback(db, question, data)
    city = extract_city(question)
    hints = await fetch_data_hints(db, city)
    data["hints"] = hints
    if hints.get("city_categories") and not data.get("match_note"):
        cats = "、".join(f"{c['category']}({c['count']})" for c in hints["city_categories"][:5])
        data["match_note"] = f"当前样本中该条件无匹配。{hints.get('city', '')}可用类别：{cats}。"
    return await _attach_rag_fallback(db, question, data)


async def _run_rule_based_query(db: AsyncSession, question: str) -> dict[str, Any]:
    """规则映射兜底（无 LLM 或 LLM 失败时使用）。"""
    template, intent_matched = await _try_template_query(db, question)
    if intent_matched and template is not None:
        if is_empty_result(template["columns"], template["rows"]):
            return await _attach_hints_if_empty(db, question, template)
        return template

    q = question.strip()
    q_lower = q.lower()

    if any(word in q for word in ("城市", "地区", "地域", "哪里", "分布")) or any(
        word in q_lower for word in ("city", "region", "distribution")
    ):
        city = extract_city(q)
        if city and any(w in q for w in ("类别", "分类", "各类")):
            return _with_defaults(await run_category_distribution_query(db, city=city))
        stmt = (
            select(DwdJobPost.city.label("city"), func.count(DwdJobPost.id).label("count"))
            .where(DwdJobPost.city != "")
            .group_by(DwdJobPost.city)
            .order_by(func.count(DwdJobPost.id).desc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [{"city": r.city or "未知", "count": r.count} for r in result.all()]
        return _with_defaults({
            "generated_sql": (
                "SELECT city, COUNT(id) AS count FROM dwd_job_posts "
                "WHERE city <> '' GROUP BY city ORDER BY count DESC LIMIT 50"
            ),
            "columns": ["city", "count"],
            "rows": rows,
            "chart_type": "bar",
            "explanation": f"按城市统计到 {len(rows)} 组岗位分布，数量越高表示该城市样本中岗位供给越集中。",
            "query_mode": "rule",
        })

    if is_avg_salary_question(q):
        return _with_defaults(await run_avg_salary_query(db, city=extract_city(q), direction=extract_direction(q)))

    if any(word in q for word in ("薪资", "工资", "最高", "高薪")) or any(
        word in q_lower for word in ("salary", "pay", "highest")
    ):
        city = extract_city(q)
        stmt = select(
            DwdJobPost.title,
            DwdJobPost.company,
            DwdJobPost.city,
            DwdJobPost.salary_min,
            DwdJobPost.salary_max,
        )
        if city:
            stmt = stmt.where(DwdJobPost.city.like(f"%{city}%"))
        stmt = stmt.order_by(DwdJobPost.salary_max.desc(), DwdJobPost.salary_min.desc()).limit(10)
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
        return _with_defaults({
            "generated_sql": (
                "SELECT title, company, city, salary_min, salary_max FROM dwd_job_posts "
                + (f"WHERE city LIKE '%{city}%' " if city else "")
                + "ORDER BY salary_max DESC, salary_min DESC LIMIT 10"
            ),
            "columns": ["title", "company", "city", "salary_min", "salary_max"],
            "rows": rows,
            "chart_type": "table",
            "explanation": "已按最高薪资和最低薪资倒序筛选岗位，适合用于查看样本中的高薪岗位。",
            "query_mode": "rule",
        })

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
        return _with_defaults({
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
        })

    if any(w in q for w in ("政策", "补贴", "资讯", "落户", "见习")):
        from ..models.models import DwdCareerArticles
        keyword = q.replace("政策资讯里", "").replace("有哪些", "").replace("相关的内容", "").strip()
        keyword = keyword[:30] if keyword else "就业"
        stmt = (
            select(DwdCareerArticles.title, DwdCareerArticles.summary, DwdCareerArticles.source, DwdCareerArticles.publish_date)
            .where(
                DwdCareerArticles.title.like(f"%{keyword}%")
                | DwdCareerArticles.summary.like(f"%{keyword}%")
                | DwdCareerArticles.content.like(f"%{keyword}%")
            )
            .order_by(DwdCareerArticles.publish_date.desc().nulls_last())
            .limit(20)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "title": r.title,
                "summary": (r.summary or "")[:120],
                "source": r.source,
                "publish_date": r.publish_date.isoformat() if r.publish_date else "",
            }
            for r in result.all()
        ]
        return _with_defaults({
            "generated_sql": f"SELECT title, summary, source, publish_date FROM dwd_career_articles WHERE title LIKE '%{keyword}%' LIMIT 20",
            "columns": ["title", "summary", "source", "publish_date"],
            "rows": rows,
            "chart_type": "table",
            "explanation": f"已从政策/就业资讯库检索「{keyword}」相关内容 {len(rows)} 条。复杂政策解读也可前往「政策问答」页。",
            "query_mode": "rule",
        })

    keyword = q.replace("岗位", "").replace("招聘", "").strip()
    direction = extract_direction(q)
    stmt = select(DwdJobPost.title, DwdJobPost.company, DwdJobPost.city, DwdJobPost.category)
    if direction:
        from .query_intent import _direction_filter
        df = _direction_filter(direction)
        if df is not None:
            stmt = stmt.where(df)
        city = extract_city(q)
        if city:
            stmt = stmt.where(DwdJobPost.city.like(f"%{city}%"))
    elif keyword:
        stmt = stmt.where(DwdJobPost.title.like(f"%{keyword}%"))
    else:
        stmt = stmt.where(DwdJobPost.id > 0)
    stmt = stmt.order_by(DwdJobPost.created_at.desc()).limit(50)
    result = await db.execute(stmt)
    rows = [
        {"title": r.title, "company": r.company, "city": r.city, "category": r.category}
        for r in result.all()
    ]
    label = keyword or (direction["term"] if direction else "全部")
    return _with_defaults({
        "generated_sql": "SELECT title, company, city, category FROM dwd_job_posts WHERE ... ORDER BY created_at DESC LIMIT 50",
        "columns": ["title", "company", "city", "category"],
        "rows": rows,
        "chart_type": "table",
        "explanation": f"已按关键词「{label}」检索最近岗位，最多返回 50 条。",
        "query_mode": "rule",
    })


async def _run_llm_query(db: AsyncSession, question: str, schema_info: str) -> dict[str, Any]:
    """LLM 生成 SQL → 校验执行 → 零结果重试 → LLM 解释。"""
    from .sql_executor import validate_sql

    raw_sql = await llm_service.text_to_sql(question, schema_info)
    sql = validate_sql(raw_sql)
    columns, rows = await execute_readonly_sql(db, sql)

    if is_empty_result(columns, rows):
        relaxed = await _retry_relaxed_query(db, question)
        if relaxed:
            return relaxed
        data = _with_defaults({
            "generated_sql": sql,
            "columns": columns,
            "rows": rows,
            "chart_type": infer_chart_type(columns, rows),
            "explanation": _template_explanation(question, 0, "table"),
            "query_mode": "llm",
        })
        return await _attach_hints_if_empty(db, question, data)

    chart_type = infer_chart_type(columns, rows)
    explanation = await _explain_with_llm(question, sql, columns, rows)
    return _with_defaults({
        "generated_sql": sql,
        "columns": columns,
        "rows": rows,
        "chart_type": chart_type,
        "explanation": explanation,
        "query_mode": "llm",
        "matched_count": len(rows),
    })


async def run_data_query(db: AsyncSession, question: str) -> dict[str, Any]:
    """智能问数入口：模板意图 → LLM Text-to-SQL → 零结果重试 → 规则兜底。"""
    q = question.strip()
    if not q:
        raise ValueError("问题不能为空")

    template, intent_matched = await _try_template_query(db, q)
    if intent_matched and template is not None:
        if is_empty_result(template["columns"], template["rows"]):
            return await _attach_hints_if_empty(db, q, template)
        return template

    stats = await fetch_schema_stats(db)
    schema_info = build_enriched_schema(stats, QUERY_SQL_HINTS)

    if llm_service.is_provider_ready():
        if llm_service._active_provider() == "ollama":
            status = await llm_service.check_ollama_status()
            if not status.get("online"):
                data = await _run_rule_based_query(db, q)
                return await _attach_hints_if_empty(db, q, data)
        try:
            return await _run_llm_query(db, q, schema_info)
        except (SqlValidationError, Exception):
            pass

    data = await _run_rule_based_query(db, q)
    if is_empty_result(data.get("columns") or [], data.get("rows") or []):
        relaxed = await _retry_relaxed_query(db, q)
        if relaxed:
            return relaxed
    return await _attach_hints_if_empty(db, q, data)
