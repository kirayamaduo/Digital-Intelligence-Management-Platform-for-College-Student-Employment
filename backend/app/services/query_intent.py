"""问数意图解析 — 同义词映射、模板参数提取、空结果判定。"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import DwdJobPost

# 与 cleaner.CATEGORY_KEYWORDS 对齐的用户口语 → 库内 category / 标题关键词
DIRECTION_SYNONYMS: dict[str, dict[str, list[str]]] = {
    "软件开发": {"categories": ["前端", "后端", "算法", "测试", "前端开发", "后端开发"], "title_keywords": ["开发", "工程师"]},
    "软件工程": {"categories": ["前端", "后端", "算法", "测试"], "title_keywords": ["开发", "工程师"]},
    "开发": {"categories": ["前端", "后端", "算法", "测试", "运维", "前端开发", "后端开发"], "title_keywords": ["开发"]},
    "前端": {"categories": ["前端", "前端开发"], "title_keywords": ["前端", "Web", "H5"]},
    "后端": {"categories": ["后端", "后端开发"], "title_keywords": ["后端", "Java", "Go", "Python"]},
    "Java": {"categories": ["后端", "后端开发"], "title_keywords": ["Java"]},
    "Python": {"categories": ["后端", "数据", "算法"], "title_keywords": ["Python"]},
    "算法": {"categories": ["算法", "人工智能"], "title_keywords": ["算法", "机器学习", "AI"]},
    "人工智能": {"categories": ["算法", "人工智能"], "title_keywords": ["算法", "AI", "机器学习"]},
    "数据": {"categories": ["数据", "数据分析"], "title_keywords": ["数据"]},
    "数据分析": {"categories": ["数据", "数据分析"], "title_keywords": ["数据分析", "BI"]},
    "产品": {"categories": ["产品"], "title_keywords": ["产品"]},
    "运维": {"categories": ["运维"], "title_keywords": ["运维", "SRE", "DevOps"]},
    "测试": {"categories": ["测试"], "title_keywords": ["测试", "QA"]},
    "设计": {"categories": ["设计"], "title_keywords": ["设计", "UI", "UX"]},
    "嵌入式": {"categories": ["嵌入式"], "title_keywords": ["嵌入式", "C++"]},
    "运营": {"categories": ["运营"], "title_keywords": ["运营"]},
}

MAJOR_CITIES = (
    "成都", "北京", "上海", "深圳", "广州", "杭州", "武汉", "西安", "南京",
    "重庆", "苏州", "长沙", "绵阳", "天津", "青岛", "厦门", "合肥", "郑州",
)

QUERY_SQL_HINTS = """
查询规则（SQLite）：
1. category 是岗位分类字段，常见取值为：前端、后端、算法、数据、产品、设计、测试、运维、嵌入式、运营、其他（及少量「前端开发」「后端开发」变体）
2. 用户口语如「软件开发」「开发类」不是 category 精确值；应使用 title LIKE '%开发%' 或 category IN ('前端','后端','算法','测试')
3. 城市匹配优先用 city LIKE '%城市名%'，兼容「成都市」「四川成都」
4. 平均薪资：AVG((salary_min + salary_max) / 2.0)，且 salary_min、salary_max 均 IS NOT NULL
5. 政策/补贴类问题查 dwd_career_articles，用 title/summary/content LIKE 或 tags
""".strip()


def extract_city(question: str) -> str | None:
    for city in MAJOR_CITIES:
        if city in question:
            return city
    m = re.search(r"([\u4e00-\u9fff]{2,4})(?:市|地区)?(?:的)?(?:岗位|开发|薪资|分布)", question)
    if m:
        return m.group(1)
    return None


def extract_direction(question: str) -> dict[str, Any] | None:
    for term in sorted(DIRECTION_SYNONYMS, key=len, reverse=True):
        if term in question:
            info = DIRECTION_SYNONYMS[term]
            return {"term": term, **info}
    return None


def is_avg_salary_question(question: str) -> bool:
    return any(w in question for w in ("平均薪资", "平均工资", "薪资均值", "平均薪水", "薪资平均", "均值多少"))


def is_category_distribution_question(question: str) -> bool:
    return any(w in question for w in ("分布", "各类别", "分类", "占比", "多少类")) and any(
        w in question for w in ("岗位", "类别", "category", "城市", "地区") + MAJOR_CITIES
    )


def is_city_category_count_question(question: str) -> bool:
    city = extract_city(question)
    return bool(city) and any(w in question for w in ("各类", "分别", "各岗位", "类别", "分布"))


def is_empty_result(columns: list[str], rows: list[dict[str, Any]]) -> bool:
    if not rows:
        return True
    if len(rows) == 1:
        row = rows[0]
        if all(v is None or v == "" for v in row.values()):
            return True
        count_val = row.get("job_count") or row.get("count") or row.get("cnt")
        avg_keys = [k for k in row if "avg" in k.lower() or k in ("avg_salary", "average_salary")]
        if count_val == 0:
            return True
        if avg_keys and all(row.get(k) is None for k in avg_keys):
            if count_val in (None, 0):
                return True
    return False


def _direction_filter(direction: dict[str, Any] | None):
    if not direction:
        return None
    parts = []
    cats = direction.get("categories") or []
    if cats:
        parts.append(DwdJobPost.category.in_(cats))
        parts.extend(DwdJobPost.category.like(f"%{c}%") for c in cats)
    for kw in direction.get("title_keywords") or []:
        parts.append(DwdJobPost.title.like(f"%{kw}%"))
    return or_(*parts) if parts else None


async def fetch_schema_stats(db: AsyncSession) -> dict[str, list[str]]:
    cat_rows = await db.execute(
        select(DwdJobPost.category, func.count(DwdJobPost.id))
        .where(DwdJobPost.category != "")
        .group_by(DwdJobPost.category)
        .order_by(func.count(DwdJobPost.id).desc())
        .limit(15)
    )
    city_rows = await db.execute(
        select(DwdJobPost.city, func.count(DwdJobPost.id))
        .where(DwdJobPost.city != "")
        .group_by(DwdJobPost.city)
        .order_by(func.count(DwdJobPost.id).desc())
        .limit(12)
    )
    return {
        "categories": [f"{r.category}({r[1]})" for r in cat_rows.all()],
        "cities": [f"{r.city}({r[1]})" for r in city_rows.all()],
    }


async def fetch_data_hints(db: AsyncSession, city: str | None) -> dict[str, Any]:
    """空结果时返回可用维度，供前端展示。"""
    hints: dict[str, Any] = {"suggestions": []}
    if city:
        cat_rows = await db.execute(
            select(DwdJobPost.category, func.count(DwdJobPost.id))
            .where(DwdJobPost.city.like(f"%{city}%"), DwdJobPost.category != "")
            .group_by(DwdJobPost.category)
            .order_by(func.count(DwdJobPost.id).desc())
            .limit(8)
        )
        cats = [{"category": r.category, "count": r[1]} for r in cat_rows.all()]
        total = sum(c["count"] for c in cats)
        hints["city"] = city
        hints["city_job_total"] = total
        hints["city_categories"] = cats
        if cats:
            top = cats[0]["category"]
            hints["suggestions"].append(f"{city}{top}岗位平均薪资是多少？")
            hints["suggestions"].append(f"{city}各岗位类别数量分布")
    if not hints["suggestions"]:
        hints["suggestions"] = [
            "岗位的地域分布如何？",
            "最近一周的采集趋势怎样？",
            "薪资最高的岗位有哪些？",
        ]
    return hints


async def run_avg_salary_query(
    db: AsyncSession,
    *,
    city: str | None,
    direction: dict[str, Any] | None,
    relaxed: bool = False,
) -> dict[str, Any]:
    conditions = [
        DwdJobPost.salary_min.isnot(None),
        DwdJobPost.salary_max.isnot(None),
    ]
    if city:
        conditions.append(DwdJobPost.city.like(f"%{city}%"))
    df = _direction_filter(direction)
    if df is not None:
        conditions.append(df)

    stmt = (
        select(
            func.round(func.avg((DwdJobPost.salary_min + DwdJobPost.salary_max) / 2.0), 2).label("avg_salary"),
            func.count(DwdJobPost.id).label("job_count"),
        )
        .where(*conditions)
    )
    result = await db.execute(stmt)
    row = result.one()
    avg_salary = float(row.avg_salary) if row.avg_salary is not None else None
    job_count = int(row.job_count or 0)

    city_part = f"city LIKE '%{city}%'" if city else "1=1"
    dir_part = ""
    if direction:
        cats = "', '".join(direction["categories"][:4])
        dir_part = f" AND (title LIKE '%开发%' OR category IN ('{cats}'))"

    sql = (
        "SELECT ROUND(AVG((salary_min + salary_max) / 2.0), 2) AS avg_salary, "
        f"COUNT(*) AS job_count FROM dwd_job_posts "
        f"WHERE salary_min IS NOT NULL AND salary_max IS NOT NULL AND {city_part}{dir_part}"
    )

    scope_parts = []
    if city:
        scope_parts.append(city)
    if direction:
        scope_parts.append(direction["term"])
    scope = "·".join(scope_parts) if scope_parts else "全库"

    if job_count == 0 and direction and not relaxed:
        return await run_avg_salary_query(db, city=city, direction=None, relaxed=True)

    match_mode = "relaxed" if relaxed and direction else "exact"
    match_note = ""
    if relaxed and direction:
        match_note = f"未找到「{direction['term']}」精确分类，已放宽为{'仅按城市' if city else '全库'}统计。"

    # 按类别拆分，便于出柱状图对比
    breakdown_stmt = (
        select(
            DwdJobPost.category.label("category"),
            func.round(func.avg((DwdJobPost.salary_min + DwdJobPost.salary_max) / 2.0), 2).label("avg_salary"),
            func.count(DwdJobPost.id).label("job_count"),
        )
        .where(*conditions, DwdJobPost.category != "")
        .group_by(DwdJobPost.category)
        .order_by(func.avg((DwdJobPost.salary_min + DwdJobPost.salary_max) / 2.0).desc())
        .limit(20)
    )
    breakdown_result = await db.execute(breakdown_stmt)
    breakdown = [
        {
            "category": r.category or "未知",
            "avg_salary": float(r.avg_salary) if r.avg_salary is not None else None,
            "job_count": int(r.job_count or 0),
        }
        for r in breakdown_result.all()
    ]

    explanation = ""
    if job_count == 0:
        explanation = f"当前样本中未找到符合条件的薪资记录（范围：{scope}）。"
    else:
        unit = "K/月"
        explanation = f"基于 {job_count} 条有效薪资样本，{scope} 岗位平均薪资约 **{avg_salary}{unit}**。"
        if len(breakdown) >= 2:
            top = breakdown[0]
            explanation += f"其中 {top['category']} 类最高，约 {top['avg_salary']}{unit}。"
        if match_note:
            explanation = match_note + " " + explanation

    # 多个类别时返回明细并出柱状图；否则保留单值表格
    if len(breakdown) >= 2:
        breakdown_sql = (
            "SELECT category, ROUND(AVG((salary_min + salary_max) / 2.0), 2) AS avg_salary, "
            "COUNT(*) AS job_count FROM dwd_job_posts "
            f"WHERE salary_min IS NOT NULL AND salary_max IS NOT NULL AND {city_part}{dir_part} "
            "AND category <> '' GROUP BY category ORDER BY avg_salary DESC LIMIT 20"
        )
        return {
            "generated_sql": breakdown_sql,
            "columns": ["category", "avg_salary", "job_count"],
            "rows": breakdown,
            "chart_type": "bar",
            "explanation": explanation,
            "query_mode": "template",
            "match_mode": match_mode,
            "match_note": match_note,
            "matched_count": job_count,
        }

    return {
        "generated_sql": sql,
        "columns": ["avg_salary", "job_count"],
        "rows": [{"avg_salary": avg_salary, "job_count": job_count}],
        "chart_type": "table",
        "explanation": explanation,
        "query_mode": "template",
        "match_mode": match_mode,
        "match_note": match_note,
        "matched_count": job_count,
    }


async def run_category_distribution_query(
    db: AsyncSession,
    *,
    city: str | None,
) -> dict[str, Any]:
    stmt = (
        select(DwdJobPost.category.label("category"), func.count(DwdJobPost.id).label("count"))
        .where(DwdJobPost.category != "")
    )
    if city:
        stmt = stmt.where(DwdJobPost.city.like(f"%{city}%"))
    stmt = stmt.group_by(DwdJobPost.category).order_by(func.count(DwdJobPost.id).desc()).limit(50)
    result = await db.execute(stmt)
    rows = [{"category": r.category or "未知", "count": r.count} for r in result.all()]

    city_clause = f" WHERE city LIKE '%{city}%' AND category <> ''" if city else " WHERE category <> ''"
    sql = (
        "SELECT category, COUNT(id) AS count FROM dwd_job_posts"
        f"{city_clause} GROUP BY category ORDER BY count DESC LIMIT 50"
    )
    scope = f"{city}地区" if city else "全库"
    return {
        "generated_sql": sql,
        "columns": ["category", "count"],
        "rows": rows,
        "chart_type": "bar" if rows else "table",
        "explanation": f"已统计{scope}各岗位类别数量，共 {len(rows)} 个分类。",
        "query_mode": "template",
        "match_mode": "exact",
        "match_note": "",
        "matched_count": sum(r["count"] for r in rows),
    }
