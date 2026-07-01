"""清洗规则引擎 - 从数据库读取配置规则的执行引擎

取代 cleaner.py 中的硬编码映射，管理员可通过 API/UI 增删改规则。
"""
import re
import hashlib
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import CleaningRule, DwdJobPost
from .cleaner import looks_like_job, dwd_record_exists


async def get_rules(db: AsyncSession, field: str = None) -> list[CleaningRule]:
    """从数据库获取启用的清洗规则，按优先级排序"""
    query = select(CleaningRule).where(CleaningRule.enabled == True).order_by(CleaningRule.priority)
    if field:
        query = query.where(CleaningRule.field == field)
    result = await db.execute(query)
    return list(result.scalars().all())


async def apply_rules(value: str, rules: list[CleaningRule]) -> tuple[str, list[str]]:
    """对单个值应用所有匹配的规则，返回 (清洗后值, 变更说明列表)"""
    if not value:
        return value, []
    
    result = value
    changes = []
    
    for rule in rules:
        old = result
        if rule.rule_type == "replace":
            # 简单文本替换
            if rule.pattern and rule.pattern in result:
                result = result.replace(rule.pattern, rule.replacement)
        elif rule.rule_type == "regex":
            # 正则替换
            try:
                result = re.sub(rule.pattern, rule.replacement, result)
            except re.error:
                pass
        elif rule.rule_type == "map":
            # 映射表
            if rule.mapping and isinstance(rule.mapping, dict):
                result = rule.mapping.get(result.strip(), result)
        elif rule.rule_type == "remove":
            # 移除匹配内容
            try:
                result = re.sub(rule.pattern, "", result).strip()
            except re.error:
                pass
        
        if result != old:
            changes.append(f"{rule.name}: {old[:20]} → {result[:20]}")
    
    return result, changes


async def clean_with_rules(
    db: AsyncSession,
    title: str,
    company: str = "",
    salary_text: str = "",
    city: str = "",
    education: str = "",
    experience: str = "",
    source: str = "",
    source_url: str = "",
) -> dict:
    """使用数据库中的规则对单条记录进行清洗"""
    # 加载各字段的规则
    all_rules = await get_rules(db)
    rules_by_field = {}
    for r in all_rules:
        rules_by_field.setdefault(r.field, []).append(r)
    
    report = {"changes": []}
    
    # 对每个字段应用规则
    clean_title, title_changes = await apply_rules(title, rules_by_field.get("title", []))
    report["changes"].extend(title_changes)
    
    clean_company, comp_changes = await apply_rules(company, rules_by_field.get("company", []))
    report["changes"].extend(comp_changes)
    
    clean_city, city_changes = await apply_rules(city, rules_by_field.get("city", []))
    report["changes"].extend(city_changes)
    
    clean_edu, edu_changes = await apply_rules(education, rules_by_field.get("education", []))
    report["changes"].extend(edu_changes)
    
    clean_exp, exp_changes = await apply_rules(experience, rules_by_field.get("experience", []))
    report["changes"].extend(exp_changes)
    
    # 薪资需要特殊处理
    salary_min, salary_max, salary_unit = extract_salary_from_text(salary_text or title)
    salary_display = format_salary_display(salary_min, salary_max, salary_unit)
    
    # 岗位分类
    category = classify_by_title(clean_title)
    
    # 指纹去重
    fingerprint = compute_fingerprint(clean_title, clean_company, clean_city)
    
    return {
        "title": clean_title,
        "company": clean_company,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_display": salary_display,
        "city": clean_city,
        "education": clean_edu,
        "experience": clean_exp,
        "category": category,
        "description": "",
        "source": source,
        "source_url": source_url,
        "fingerprint": fingerprint,
        "report": report,
    }


def extract_salary_from_text(text: str) -> tuple[Optional[float], Optional[float], str]:
    """从文本中提取薪资范围"""
    if not text:
        return None, None, "面议"
    
    text = text.strip()
    
    # 万/年 格式 (15W-25W)
    w_match = re.search(r'(\d+)\s*[Ww]\s*[-–—~到至]+\s*(\d+)\s*[Ww]', text)
    if w_match:
        lo = round(float(w_match.group(1)) * 10 / 12, 1)  # 万/年 ≈ K/月 *10/12
        hi = round(float(w_match.group(2)) * 10 / 12, 1)
        return lo, hi, "K/月"
    
    # USDT 或美元格式
    usdt = re.search(r'(\d+)\s*[Uu][Ss][Dd][Tt]?\s*[-–—~]+\s*(\d+)\s*[Uu][Ss][Dd][Tt]?', text)
    if usdt:
        return float(usdt.group(1)), float(usdt.group(2)), "USDT"
    
    # K 格式
    k_match = re.search(r'(\d+(?:\.\d+)?)\s*[Kk]\s*[-–—~到至]+\s*(\d+(?:\.\d+)?)\s*[Kk]', text)
    if k_match:
        return float(k_match.group(1)), float(k_match.group(2)), "K/月"
    
    single_k = re.search(r'(\d+(?:\.\d+)?)\s*[Kk]', text)
    if single_k:
        return None, float(single_k.group(1)), "K/月"
    
    yuan_match = re.search(r'(\d+)\s*[-–—~到至]+\s*(\d+)\s*元', text)
    if yuan_match:
        return round(float(yuan_match.group(1)) / 1000, 1), round(float(yuan_match.group(2)) / 1000, 1), "K/月"
    
    daily = re.search(r'(\d+)\s*[-–—~到至]+\s*(\d+)\s*/[每]天', text)
    if daily:
        return round(float(daily.group(1)) * 22 / 1000, 1), round(float(daily.group(2)) * 22 / 1000, 1), "K/月"
    
    if "面议" in text:
        return None, None, "面议"
    
    return None, None, "未解析"


def format_salary_display(salary_min: Optional[float], salary_max: Optional[float], unit: str) -> str:
    if unit in ("面议", "未解析"):
        return unit
    if salary_min and salary_max:
        return f"{salary_min}-{salary_max}{unit}"
    elif salary_min:
        return f"{salary_min}{unit}起"
    elif salary_max:
        return f"至{salary_max}{unit}"
    return unit


def classify_by_title(title: str) -> str:
    """基于标题关键词分类"""
    if not title:
        return "其他"
    categories = {
        "前端": ["前端", "HTML", "CSS", "JavaScript", "Vue", "React", "小程序", "H5", "Web前端", "移动端"],
        "后端": ["后端", "Java", "Spring", "Go", "Golang", "Python", "PHP", "C#", "微服务", "后端开发"],
        "算法": ["算法", "机器学习", "深度学习", "NLP", "CV", "推荐系统", "LLM", "大模型", "AI"],
        "数据": ["数据分析", "大数据", "数据开发", "数据仓库", "ETL", "BI", "DBA", "数据库"],
        "产品": ["产品经理", "产品运营", "产品助理", "产品总监"],
        "设计": ["UI", "UX", "视觉设计", "交互设计", "平面设计", "美工", "Product Designer"],
        "测试": ["测试", "QA", "测试开发", "自动化测试"],
        "运维": ["运维", "DevOps", "SRE", "运维开发"],
        "嵌入式": ["嵌入式", "单片机", "ARM", "RTOS", "硬件工程师"],
        "安全": ["安全", "逆向", "渗透", "Android安全", "网络安全"],
    }
    for cat, keywords in categories.items():
        for kw in keywords:
            if kw.lower() in title.lower():
                return cat
    return "其他"


def compute_fingerprint(title: str, company: str, city: str) -> str:
    raw = f"{title}|{company}|{city}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


async def batch_clean_with_rules(db: AsyncSession, raw_records: list[dict]) -> dict:
    """批量清洗，使用数据库中的规则

    质量门禁（quality_gate）是真正的写入前置拦截：未通过岗位识别门禁（非招聘岗位）
    或与 DWD 现有记录重复的数据不会写入 DwdJobPost，而是计入 rejected_non_job /
    duplicates_skipped 统计，供人工/AI 后续复核处理。
    """
    stats = {
        "total": 0,
        "cleaned": 0,
        "duplicates_skipped": 0,
        "rejected_non_job": 0,
        "errors": 0,
        "fingerprints": set(),
        "failed_samples": [],
        "rejected_samples": [],
    }
    
    for record in raw_records:
        stats["total"] += 1
        try:
            cleaned = await clean_with_rules(
                db,
                title=record.get("title", ""),
                company=record.get("company", ""),
                salary_text=record.get("salary_text", ""),
                city=record.get("city", ""),
                education=record.get("education", ""),
                experience=record.get("experience", ""),
                source=record.get("source", ""),
                source_url=record.get("source_url", ""),
            )

            # 语义校验：与 batch_clean_and_save 共用同一套「是否真的是岗位」判断，
            # 避免规则清洗接口把非岗位内容（开源仓库/资讯/论文等）也写进岗位库。
            if not looks_like_job(
                cleaned["title"],
                category=cleaned.get("category", ""),
                salary_min=cleaned.get("salary_min"),
                salary_max=cleaned.get("salary_max"),
                experience=cleaned.get("experience", ""),
                education=cleaned.get("education", ""),
                company=cleaned.get("company", ""),
                source=cleaned.get("source", ""),
            ):
                stats["rejected_non_job"] += 1
                if len(stats["rejected_samples"]) < 8:
                    stats["rejected_samples"].append({
                        "url": record.get("source_url", ""),
                        "preview": record.get("_raw_preview") or record.get("title", ""),
                        "reason": "未通过岗位识别门禁，需改走资讯/知识库/其他清洗策略",
                    })
                continue

            if cleaned["fingerprint"] in stats["fingerprints"] or await dwd_record_exists(
                db, cleaned["title"], cleaned["company"], cleaned["city"]
            ):
                stats["duplicates_skipped"] += 1
                continue
            stats["fingerprints"].add(cleaned["fingerprint"])
            
            dwd = DwdJobPost(
                title=cleaned["title"],
                company=cleaned["company"],
                salary_min=cleaned["salary_min"],
                salary_max=cleaned["salary_max"],
                city=cleaned["city"],
                education=cleaned["education"],
                experience=cleaned["experience"],
                category=cleaned["category"],
                description=cleaned.get("description", ""),
                source=cleaned["source"],
                source_url=cleaned.get("source_url", ""),
            )
            db.add(dwd)
            stats["cleaned"] += 1
        except Exception as e:
            stats["errors"] += 1
            if len(stats["failed_samples"]) < 8:
                stats["failed_samples"].append({
                    "url": record.get("source_url", ""),
                    "preview": record.get("_raw_preview") or record.get("title", ""),
                    "reason": str(e)[:300],
                })
            print(f"Clean error: {e}")
    
    stats["quality_gate"] = {
        "passed": stats["errors"] == 0 and stats["rejected_non_job"] == 0,
        "failed": stats["errors"] + stats["rejected_non_job"],
        "checked": stats["total"],
    }
    await db.commit()
    return stats
