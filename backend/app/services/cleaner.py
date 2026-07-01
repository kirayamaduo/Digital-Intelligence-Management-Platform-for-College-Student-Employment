"""数据清洗与标准化服务 - 智能清洗管道

功能：
1. 薪资量化：统一转为 K/月（如 10K-15K/月）
2. 城市标准化：统一到地级市（如 成都市→成都、四川成都→成都）
3. 重复检测：基于标题+公司+城市去重
4. 学历标准化：本科→本科、硕士及以上→硕士
5. 岗位分类：基于标题关键词自动归类
"""
import re
import hashlib
from datetime import datetime
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession


# ---- 城市标准化映射 ----
CITY_MAP = {
    "成都": "成都", "成都市": "成都", "四川成都": "成都", "蓉": "成都",
    "绵阳": "绵阳", "绵阳市": "绵阳", "四川绵阳": "绵阳",
    "重庆": "重庆", "重庆市": "重庆",
    "北京": "北京", "北京市": "北京",
    "上海": "上海", "上海市": "上海",
    "广州": "广州", "广州市": "广州", "广东广州": "广州",
    "深圳": "深圳", "深圳市": "深圳", "广东深圳": "深圳",
    "杭州": "杭州", "杭州市": "杭州", "浙江杭州": "杭州",
    "武汉": "武汉", "武汉市": "武汉", "湖北武汉": "武汉",
    "西安": "西安", "西安市": "西安", "陕西西安": "西安",
    "南京": "南京", "南京市": "南京", "江苏南京": "南京",
}


# ---- 学历标准化 ----
EDUCATION_MAP = {
    "不限": "不限", "学历不限": "不限",
    "大专": "大专", "专科": "大专",
    "本科": "本科", "学士": "本科", "大学本科": "本科",
    "硕士": "硕士", "研究生": "硕士", "硕士研究生": "硕士",
    "博士": "博士", "博士研究生": "博士",
    "MBA": "硕士", "EMBA": "硕士",
}


# ---- 岗位分类关键词 ----
CATEGORY_KEYWORDS = {
    "前端": ["前端", "HTML", "CSS", "JavaScript", "Vue", "React", "小程序", "H5", "Web前端", "移动端"],
    "后端": ["后端", "Java", "Spring", "Go", "Golang", "Python后端", "PHP", "C#", ".NET", "微服务"],
    "算法": ["算法", "机器学习", "深度学习", "NLP", "CV", "推荐系统", "LLM", "大模型", "AI"],
    "数据": ["数据分析", "大数据", "数据开发", "数据仓库", "ETL", "BI", "数据挖掘", "数仓"],
    "产品": ["产品经理", "产品运营", "产品助理", "产品总监", "产品专家"],
    "设计": ["UI", "UX", "视觉设计", "交互设计", "平面设计", "美工"],
    "测试": ["测试", "QA", "测试开发", "自动化测试", "功能测试"],
    "运维": ["运维", "DevOps", "SRE", "运维开发", "DBA", "数据库管理"],
    "嵌入式": ["嵌入式", "C/C++", "单片机", "ARM", "Linux驱动", "RTOS"],
    "运营": ["运营", "新媒体", "内容运营", "用户运营", "社群运营"],
}


def extract_salary(text: str) -> tuple[Optional[float], Optional[float], str]:
    """从文本中提取薪资范围，统一转为 K/月 格式
    
    支持格式：
    - 10K-15K → (10, 15, "K/月")
    - 10k-15k → (10, 15, "K/月")
    - 10000-15000元/月 → (10, 15, "K/月")
    - 8-12K → (8, 12, "K/月")
    - 15K以上 → (15, None, "K/月")
    - 面议 → (None, None, "面议")
    - 200-300/天 → (4, 6, "K/月")  # 按22工作日折算
    """
    if not text:
        return None, None, "面议"
    
    text = text.strip()
    
    # 面议
    if "面议" in text or "薪资面议" in text:
        return None, None, "面议"
    
    # K 格式
    k_match = re.search(r'(\d+(?:\.\d+)?)\s*[Kk]\s*[-–—to到至]+\s*(\d+(?:\.\d+)?)\s*[Kk]', text)
    if k_match:
        return float(k_match.group(1)), float(k_match.group(2)), "K/月"
    
    # 单K格式
    single_k = re.search(r'(\d+(?:\.\d+)?)\s*[Kk]\s*以上', text)
    if single_k:
        return float(single_k.group(1)), None, "K/月"
    single_k = re.search(r'(\d+(?:\.\d+)?)\s*[Kk]', text)
    if single_k:
        return None, float(single_k.group(1)), "K/月"
    
    # 元/月 格式
    yuan_match = re.search(r'(\d+)\s*[-–—to到至]+\s*(\d+)\s*元', text)
    if yuan_match:
        return round(float(yuan_match.group(1)) / 1000, 1), round(float(yuan_match.group(2)) / 1000, 1), "K/月"
    
    single_yuan = re.search(r'(\d+)\s*元', text)
    if single_yuan:
        return None, round(float(single_yuan.group(1)) / 1000, 1), "K/月"
    
    # 日薪格式（按22天折算）
    daily = re.search(r'(\d+)\s*[-–—to到至]+\s*(\d+)\s*[/每]天', text)
    if daily:
        return round(float(daily.group(1)) * 22 / 1000, 1), round(float(daily.group(2)) * 22 / 1000, 1), "K/月"
    
    return None, None, "未解析"


def standardize_city(raw_city: str) -> str:
    """标准化城市名称到地级市"""
    if not raw_city:
        return "未知"
    raw = raw_city.strip()
    return CITY_MAP.get(raw, raw)


def standardize_education(raw: str) -> str:
    """标准化学历要求"""
    if not raw:
        return "不限"
    raw = raw.strip()
    return EDUCATION_MAP.get(raw, raw)


def classify_job(title: str) -> str:
    """基于标题关键词进行岗位分类"""
    if not title:
        return "其他"
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in title.lower():
                return category
    return "其他"


# ---- 「是否岗位」识别：岗位角色关键词（中英文） ----
JOB_ROLE_KEYWORDS = (
    # 中文岗位/职能
    "工程师", "开发", "程序员", "架构师", "设计师", "设计", "经理", "主管", "总监",
    "专员", "助理", "顾问", "分析师", "研究员", "科学家", "运营", "市场", "销售",
    "客服", "测试", "运维", "实习", "招聘", "招考", "诚聘", "急聘", "岗位", "职位",
    "教师", "讲师", "编辑", "策划", "财务", "会计", "审计", "律师", "医师", "护士",
    "文员", "美工", "翻译", "采购", "行政", "人事", "产品",
    # 英文岗位/职能
    "engineer", "developer", "programmer", "architect", "designer", "manager",
    "director", "analyst", "scientist", "researcher", "intern", "hiring", "recruit",
    "specialist", "consultant", "lead", "devops", "sre", "qa", "sales", "marketing",
    "accountant", "operations", "officer", "assistant", "editor",
)

# 明显「非岗位」信号：开源仓库 owner/repo 形态 + 资讯/趋势类来源名
_REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
_NON_JOB_SOURCE_WORDS = ("github", "趋势", "trending", "arxiv", "论文", "周刊", "weekly")


def looks_like_job(
    title: str,
    category: str = "",
    salary_min: Optional[float] = None,
    salary_max: Optional[float] = None,
    experience: str = "",
    education: str = "",
    company: str = "",
    source: str = "",
) -> bool:
    """判断一条清洗后的记录是否真的是「招聘岗位」。

    采集源（如 GitHub Trending、arXiv）可能产出开源项目、论文、教程等非岗位内容，
    这些不应进入岗位库。规则：先排除明显非岗位信号，再要求至少命中一个岗位信号。
    """
    title = (title or "").strip()
    if not title:
        return False

    # 1) 明显非岗位：资讯/趋势类来源（GitHub/arXiv/周刊等）不会产出真实薪资岗位，
    #    只要无薪资即判为非岗位（避免「开发框架」这类描述里的角色词造成误判）。
    src_blob = f"{company} {source}".lower()
    if any(w in src_blob for w in _NON_JOB_SOURCE_WORDS) and salary_min is None and salary_max is None:
        return False
    if _REPO_PATTERN.match(title) and salary_min is None and salary_max is None:
        return False

    # 2) 岗位正向信号：薪资 / 角色关键词 / 明确经验门槛
    if salary_min is not None or salary_max is not None:
        return True
    role_blob = f"{title} {category}".lower()
    if any(kw.lower() in role_blob for kw in JOB_ROLE_KEYWORDS):
        return True
    if experience and experience not in ("", "不限", "应届/不限", "无"):
        return True
    if education and education not in ("", "不限"):
        return True
    return False


def extract_experience(text: str) -> str:
    """提取经验要求"""
    if not text:
        return "不限"
    if "不限" in text or "无经验" in text or "应届" in text:
        return "应届/不限"
    exp_match = re.search(r'(\d+)\s*[-–—to到至]+\s*(\d+)\s*年', text)
    if exp_match:
        return f"{exp_match.group(1)}-{exp_match.group(2)}年"
    exp_single = re.search(r'(\d+)\s*年以上', text)
    if exp_single:
        return f"{exp_single.group(1)}+年"
    return text[:20] if text else "不限"


def compute_fingerprint(title: str, company: str, city: str) -> str:
    """计算数据指纹用于去重"""
    raw = f"{title}|{company}|{city}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


async def dwd_record_exists(db: AsyncSession, title: str, company: str, city: str) -> bool:
    """跨批次去重：检查 DWD 岗位库里是否已有相同 title+company+city 的记录，
    而不是只在本批次内部去重（否则同一岗位反复清洗会反复重复入库）。"""
    from ..models.models import DwdJobPost

    existing_id = await db.scalar(
        select(DwdJobPost.id)
        .where(DwdJobPost.title == title, DwdJobPost.company == company, DwdJobPost.city == city)
        .limit(1)
    )
    return existing_id is not None


def format_salary_display(salary_min: Optional[float], salary_max: Optional[float], unit: str) -> str:
    """格式化薪资显示"""
    if unit == "面议" or unit == "未解析":
        return unit
    if salary_min and salary_max:
        return f"{salary_min}-{salary_max}{unit}"
    elif salary_min:
        return f"{salary_min}{unit}起"
    elif salary_max:
        return f"至{salary_max}{unit}"
    return unit


async def clean_job_record(
    db: AsyncSession,
    title: str,
    company: str = "",
    salary_text: str = "",
    city: str = "",
    education: str = "",
    experience: str = "",
    category: str = "",
    description: str = "",
    source: str = "",
    source_url: str = "",
) -> dict:
    """对单条岗位数据执行全量清洗，返回清洗结果
    
    返回 dict 包含清洗后的字段 + 清洗报告
    """
    report = {"changes": []}
    
    # 薪资清洗
    salary_min, salary_max, salary_unit = extract_salary(salary_text or f"{title} {description}")
    if salary_min is not None or salary_max is not None:
        salary_display = format_salary_display(salary_min, salary_max, salary_unit)
        report["changes"].append(f"薪资: {salary_text or '未提供'} → {salary_display}")
    else:
        salary_display = salary_unit
        if salary_text:
            report["changes"].append(f"薪资未解析: {salary_text}")
    
    # 城市清洗
    clean_city = standardize_city(city)
    if clean_city != city.strip():
        report["changes"].append(f"城市: {city} → {clean_city}")
    
    # 学历清洗
    clean_edu = standardize_education(education)
    if clean_edu != education.strip():
        report["changes"].append(f"学历: {education} → {clean_edu}")
    
    # 岗位分类
    if not category:
        category = classify_job(title)
        report["changes"].append(f"分类: {category}")
    
    # 经验提取
    clean_exp = extract_experience(experience)
    if clean_exp != experience.strip() and experience:
        report["changes"].append(f"经验: {experience} → {clean_exp}")
    
    # 指纹
    fingerprint = compute_fingerprint(title, company, clean_city)
    
    return {
        "title": title.strip(),
        "company": company.strip(),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_display": salary_display,
        "city": clean_city,
        "education": clean_edu,
        "experience": clean_exp,
        "category": category,
        "description": description.strip() if description else "",
        "source": source,
        "source_url": source_url,
        "fingerprint": fingerprint,
        "report": report,
    }


async def batch_clean_and_save(
    db: AsyncSession,
    raw_records: list[dict],
) -> dict:
    """批量清洗并保存到 DWD 表
    
    :param raw_records: ODS层原始记录列表
    :returns: 清洗统计
    """
    from ..ai import vector_store
    from ..models.models import DwdJobPost
    from .knowledge_index_service import index_document, job_text
    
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
            cleaned = await clean_job_record(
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

            # 岗位识别门禁：非招聘岗位（开源项目/教程/论文/资讯等）不入岗位库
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
                        "id": record.get("_ods_id"),
                        "url": record.get("source_url", ""),
                        "preview": record.get("_raw_preview") or record.get("title", ""),
                        "reason": "未通过岗位识别门禁，需改走资讯/知识库/其他清洗策略",
                    })
                continue

            # 查重：先查本批次内部指纹，再查 DWD 库里是否已有同 title+company+city 的记录
            if cleaned["fingerprint"] in stats["fingerprints"] or await dwd_record_exists(
                db, cleaned["title"], cleaned["company"], cleaned["city"]
            ):
                stats["duplicates_skipped"] += 1
                continue
            stats["fingerprints"].add(cleaned["fingerprint"])
            
            # 入库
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
            await db.flush()
            await vector_store.upsert(
                db,
                "job",
                dwd.id,
                f"{dwd.title} {dwd.company} {dwd.city} {dwd.category} {dwd.description}",
                commit=False,
            )
            await index_document(
                db,
                source_type="job",
                source_id=dwd.id,
                title=dwd.title,
                text=job_text(dwd),
                source_url=dwd.source_url or "",
                metadata={
                    "company": dwd.company,
                    "city": dwd.city,
                    "category": dwd.category,
                    "source": dwd.source,
                    "rag_candidate": True,
                },
            )
            stats["cleaned"] += 1
        except Exception as e:
            stats["errors"] += 1
            if len(stats["failed_samples"]) < 8:
                stats["failed_samples"].append({
                    "id": record.get("_ods_id"),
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
