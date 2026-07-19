"""智能人岗匹配服务 — 基于用户画像给岗位打「适配分」并做「技能缺口」分析。

设计目标（借鉴 Career-Search / gapminer / GenAI-Career-Copilot 等开源项目的核心能力，
但用本项目零配置、可离线的技术栈实现，不引入外部 embedding 依赖）：

- **零操作**：不需要用户先建简历、也不需要手动选岗，直接用画像（专业/目标岗位/城市/技能/近期兴趣）
  对 DWD 岗位库整体打分排序，给出「为你推荐的岗位」。
- **可解释**：每个岗位返回 match_score(0-100)、命中技能、技能缺口(missing_skills)、匹配原因、维度拆解。
- **混合打分**：规则分（技能重合 / 岗位方向 / 城市 / 学历 / 薪资）+ 语义分（复用 vector_store 的
  哈希/Ollama 向量余弦），二者加权，既确定可复现又能捕捉「不完全相等但相近」的岗位。

该模块是纯新增，不改动既有 `resume/match`（针对某份简历的适配评分）与 `career` copilot 的行为，
只是为它们与用户端提供一个统一、可解释的岗位匹配能力。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import vector_store
from ..data.china_regions import city_to_province
from ..models.models import DwdJobPost, User, VectorRecord

# ---------------------------------------------------------------------------
# 技能词库：用于从岗位标题/描述里识别「岗位要求技能」，再与用户画像技能比对。
# 采用「规范名 -> 别名列表」结构，命中任一别名即视为命中该技能（大小写不敏感）。
# 词库覆盖大学生就业常见方向，可持续扩充；无需外部依赖，离线可用。
# ---------------------------------------------------------------------------
SKILL_ALIASES: dict[str, list[str]] = {
    # 编程语言
    "Python": ["python"],
    "Java": ["java"],
    "C++": ["c++", "cpp"],
    "C语言": ["c语言", " c ", "c程序"],
    "C#": ["c#", "csharp", ".net", "dotnet"],
    "Go": ["golang", "go语言"],
    "JavaScript": ["javascript", "js", "es6"],
    "TypeScript": ["typescript", "ts"],
    "PHP": ["php"],
    "Rust": ["rust"],
    "Kotlin": ["kotlin"],
    "Swift": ["swift"],
    "SQL": ["sql"],
    "Shell": ["shell", "bash", "linux脚本"],
    "MATLAB": ["matlab"],
    "R语言": ["r语言"],
    # 前端
    "Vue": ["vue", "vue3", "vue2", "vuejs"],
    "React": ["react", "reactjs"],
    "Angular": ["angular"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3", "less", "sass", "scss", "tailwind"],
    "小程序": ["小程序", "微信小程序", "uniapp", "uni-app"],
    "Webpack": ["webpack", "vite", "rollup"],
    # 后端 / 框架
    "Spring": ["spring", "springboot", "spring boot", "springcloud"],
    "MyBatis": ["mybatis"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "Node.js": ["node.js", "nodejs", "node", "express", "nestjs"],
    "微服务": ["微服务", "microservice", "分布式"],
    "Redis": ["redis"],
    "MySQL": ["mysql"],
    "PostgreSQL": ["postgresql", "postgres", "pgsql"],
    "MongoDB": ["mongodb", "mongo"],
    "Kafka": ["kafka", "消息队列", "rabbitmq", "rocketmq"],
    "Elasticsearch": ["elasticsearch", "elastic", " es "],
    # 数据 / 算法 / AI
    "机器学习": ["机器学习", "machine learning", "ml"],
    "深度学习": ["深度学习", "deep learning", "神经网络"],
    "大模型": ["大模型", "llm", "大语言模型", "aigc", "生成式"],
    "自然语言处理": ["自然语言处理", "nlp"],
    "计算机视觉": ["计算机视觉", "cv", "opencv", "图像"],
    "数据分析": ["数据分析", "data analysis", "数据挖掘"],
    "数据可视化": ["数据可视化", "可视化", "bi", "tableau", "powerbi"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Pandas": ["pandas", "numpy"],
    "Spark": ["spark", "hadoop", "flink", "hive"],
    "爬虫": ["爬虫", "spider", "scrapy"],
    "推荐系统": ["推荐系统", "推荐算法"],
    # 运维 / 云 / 工具
    "Docker": ["docker", "容器"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Git": ["git", "github", "gitlab", "版本控制"],
    "Linux": ["linux", "unix", "centos", "ubuntu"],
    "CI/CD": ["ci/cd", "cicd", "jenkins", "持续集成"],
    "云计算": ["云计算", "阿里云", "腾讯云", "aws", "华为云", "云服务"],
    # 测试 / 嵌入式 / 硬件
    "自动化测试": ["自动化测试", "selenium", "pytest", "接口测试"],
    "嵌入式": ["嵌入式", "单片机", "stm32", "arm", "fpga", "驱动开发"],
    "物联网": ["物联网", "iot"],
    # 产品 / 设计 / 运营
    "产品设计": ["产品设计", "prd", "需求分析", "产品经理", "原型"],
    "Axure": ["axure"],
    "Figma": ["figma", "sketch"],
    "UI设计": ["ui设计", "视觉设计", "交互设计", "ux"],
    "Photoshop": ["photoshop", "ps ", "ai设计", "illustrator"],
    "运营": ["运营", "用户运营", "内容运营", "活动运营", "增长"],
    "新媒体": ["新媒体", "短视频", "抖音", "小红书", "自媒体"],
    "数据运营": ["数据运营", "埋点", "ab测试", "a/b"],
    # 通用职场技能
    "英语": ["英语", "english", "cet", "六级", "四级", "托福", "雅思"],
    "项目管理": ["项目管理", "pmp", "敏捷", "scrum", "项目协调"],
    "办公软件": ["office", "excel", "ppt", "word", "wps"],
    "文案写作": ["文案", "写作", "撰写", "公文"],
    "沟通协调": ["沟通", "协调", "团队协作", "跨部门"],
    "市场营销": ["市场营销", "marketing", "品牌", "推广", "seo", "sem"],
    "财务": ["财务", "会计", "审计", "报税", "cpa"],
    "法律": ["法律", "法务", "合规", "合同审核"],
    "销售": ["销售", "客户开发", "商务", "bd"],
    "人力资源": ["人力资源", "hr", "招聘", "薪酬", "绩效"],
    # 后端补充 / 通信协议 / 中间件
    "GraphQL": ["graphql"],
    "gRPC": ["grpc"],
    "WebSocket": ["websocket", "长连接"],
    "Nginx": ["nginx", "反向代理", "负载均衡"],
    "高并发": ["高并发", "性能优化", "jvm调优", "高可用"],
    # 移动端 / 客户端
    "Android": ["android", "安卓"],
    "iOS": ["ios开发", "objective-c", "objc"],
    "Flutter": ["flutter", "dart"],
    "React Native": ["react native", "跨端开发"],
    # 游戏 / 图形
    "Unity": ["unity", "unity3d"],
    "Unreal": ["unreal", "ue4", "ue5", "虚幻引擎"],
    "游戏开发": ["游戏开发", "游戏客户端", "游戏服务器"],
    "音视频": ["音视频", "ffmpeg", "流媒体", "webrtc"],
    # 数据工程 / 大数据
    "数据仓库": ["数据仓库", "数仓", "olap", "维度建模"],
    "ETL": ["etl", "数据集成", "数据管道"],
    "ClickHouse": ["clickhouse"],
    "搜索引擎": ["搜索引擎", "lucene", "solr"],
    "统计分析": ["spss", "stata", "计量经济", "统计建模"],
    "数据结构与算法": ["数据结构", "算法与数据结构", "leetcode", "acm竞赛"],
    # 运维 / 安全 / 前沿
    "DevOps": ["devops", "sre", "系统运维", "运维开发"],
    "监控告警": ["prometheus", "grafana", "监控告警", "可观测性"],
    "网络安全": ["网络安全", "渗透测试", "信息安全", "安全攻防", "等保"],
    "区块链": ["区块链", "blockchain", "solidity", "web3", "智能合约"],
    "自动驾驶": ["自动驾驶", "slam", "感知算法"],
    # 设计 / 内容创作
    "3D建模": ["3d建模", "c4d", "blender", "3dmax", "maya"],
    "视频剪辑": ["视频剪辑", "premiere", "after effects", "剪映", "达芬奇调色"],
    # 行业方向
    "电商运营": ["电商", "淘宝运营", "天猫", "拼多多", "跨境电商", "亚马逊运营"],
    "金融量化": ["投研", "量化", "风控建模", "证券", "基金", "衍生品"],
    "供应链": ["供应链", "物流管理", "仓储", "采购管理"],
    "客户服务": ["客户服务", "售后支持", "客户成功"],
    "教育培训": ["教研", "培训讲师", "助教", "课程设计"],
    # 工科 / 硬件设计
    "机械设计": ["机械设计", "solidworks", "autocad", "proe", "catia"],
    "电路设计": ["电路设计", "pcb", "模拟电路", "altium", "cadence"],
    "土木建筑": ["土木", "建筑设计", "施工管理", "bim", "结构设计"],
}

# 学历高低序（用于学历匹配打分）
_EDU_RANK = {"大专": 1, "专科": 1, "本科": 2, "学士": 2, "硕士": 3, "研究生": 3, "博士": 4}


def _norm(text: str | None) -> str:
    return (text or "").lower()


def extract_job_skills(job: DwdJobPost) -> list[str]:
    """从岗位标题+类别+描述里抽取「岗位要求技能」（规范名，去重、保序）。"""
    haystack = f" {_norm(job.title)} {_norm(job.category)} {_norm(job.description)} "
    hits: list[str] = []
    for canonical, aliases in SKILL_ALIASES.items():
        for alias in aliases:
            if alias in haystack:
                hits.append(canonical)
                break
    return hits


def normalize_user_skills(skills: Iterable[str] | None) -> set[str]:
    """把用户自填技能对齐到技能词库的规范名（无法对齐的原样保留，参与文本命中）。

    对齐策略：优先精确匹配（规范名或别名完全相等）；否则取「最长命中别名」对应的规范名，
    避免出现「mysql 被短别名 sql 抢先命中而丢失 MySQL」这类子串误判。
    """
    out: set[str] = set()
    for raw in skills or []:
        s = _norm(str(raw)).strip()
        if not s:
            continue

        exact: str | None = None
        best_partial: str | None = None
        best_len = 0
        for canonical, aliases in SKILL_ALIASES.items():
            candidates = [_norm(canonical)] + [a.strip() for a in aliases]
            for cand in candidates:
                if not cand:
                    continue
                if s == cand:
                    exact = canonical
                    break
                # 别名作为完整片段出现在用户技能里（如 "vue3" 命中 "vue3"，"熟练python" 命中 "python"）
                if cand in s and len(cand) > best_len:
                    best_partial = canonical
                    best_len = len(cand)
            if exact:
                break

        out.add(exact or best_partial or str(raw).strip())
    return out


def _edu_rank(text: str | None) -> int:
    t = _norm(text)
    for k, v in _EDU_RANK.items():
        if k in t:
            return v
    return 0


def _position_match(target_position: str, major: str, job: DwdJobPost) -> tuple[float, str | None]:
    """岗位方向契合度：目标岗位/专业关键词 vs 岗位标题/类别。返回 0~1 与命中说明。"""
    target = _norm(target_position)
    title = f"{_norm(job.title)} {_norm(job.category)}"
    if not target:
        # 没有目标岗位时退化用专业做弱匹配
        maj = _norm(major)
        if maj and any(tok and tok in title for tok in vector_store.tokenize(maj)):
            return 0.5, None
        return 0.0, None
    if target in title or any(part and part in title for part in target.split()):
        return 1.0, f"方向契合 · {target_position}"
    toks = [t for t in vector_store.tokenize(target) if len(t) >= 2]
    if toks:
        hit = sum(1 for t in toks if t in title)
        if hit:
            return min(1.0, hit / len(toks)), f"方向相关 · {target_position}"
    return 0.0, None


def _city_match(target_city: str, job: DwdJobPost) -> tuple[float, str | None]:
    tc = (target_city or "").strip()
    jc = (job.city or "").strip()
    if not tc:
        return 0.5, None  # 未填意向城市，给中性分不惩罚
    if not jc:
        return 0.3, None
    if tc == jc or tc in jc or jc in tc:
        return 1.0, f"同城 · {jc}"
    if city_to_province(tc) and city_to_province(tc) == city_to_province(jc):
        return 0.6, f"同省 · {jc}"
    return 0.0, None


def _salary_bonus(job: DwdJobPost) -> float:
    """有明确薪资的岗位略微加分（信息更完整、更可投递），0~1。"""
    if job.salary_max:
        return 1.0
    if job.salary_min:
        return 0.6
    return 0.0


# 维度权重（合计 100）
W_SKILL = 45
W_POSITION = 22
W_CITY = 15
W_SEMANTIC = 12
W_SALARY = 6


def score_job(
    user: User,
    job: DwdJobPost,
    *,
    user_skills_norm: set[str],
    user_vec: list[float] | None,
    job_vec: list[float] | None,
    extra_keywords: list[str] | None = None,
) -> dict[str, Any]:
    """对单个岗位打分，返回匹配详情（含技能缺口）。"""
    job_skills = extract_job_skills(job)
    job_skill_set = {_norm(s) for s in job_skills}
    user_norm_lower = {_norm(s) for s in user_skills_norm}

    matched_skills = [s for s in job_skills if _norm(s) in user_norm_lower]
    missing_skills = [s for s in job_skills if _norm(s) not in user_norm_lower]

    # 技能维度：命中比例；岗位没抽到技能词时给中性分，避免"信息缺失=0分"误伤
    if job_skill_set:
        skill_ratio = len(matched_skills) / len(job_skill_set)
    else:
        skill_ratio = 0.5
    skill_pts = skill_ratio * W_SKILL

    pos_ratio, pos_reason = _position_match(user.target_position or "", user.major or "", job)
    pos_pts = pos_ratio * W_POSITION

    city_ratio, city_reason = _city_match(user.target_city or "", job)
    city_pts = city_ratio * W_CITY

    if user_vec is not None and job_vec is not None and len(user_vec) == len(job_vec):
        sem = max(0.0, vector_store.cosine(user_vec, job_vec))
    else:
        sem = 0.0
    sem_pts = sem * W_SEMANTIC

    salary_pts = _salary_bonus(job) * W_SALARY

    total = round(skill_pts + pos_pts + city_pts + sem_pts + salary_pts)
    total = max(0, min(100, total))

    reasons: list[str] = []
    if matched_skills:
        reasons.append("命中技能：" + "、".join(matched_skills[:4]))
    if pos_reason:
        reasons.append(pos_reason)
    if city_reason:
        reasons.append(city_reason)
    if not reasons and sem >= 0.35:
        reasons.append("画像语义相近")
    if not reasons:
        reasons.append("可拓展的岗位方向")

    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "city": job.city,
        "district": job.district,
        "category": job.category,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "education": job.education,
        "experience": job.experience,
        "source": job.source,
        "source_url": job.source_url,
        "publish_date": job.publish_date.isoformat() if job.publish_date else None,
        "match_score": total,
        "matched_skills": matched_skills[:8],
        "missing_skills": missing_skills[:8],
        "reason": "；".join(reasons),
        "dimensions": [
            {"name": "技能匹配", "score": round(skill_pts), "full": W_SKILL},
            {"name": "岗位方向", "score": round(pos_pts), "full": W_POSITION},
            {"name": "城市匹配", "score": round(city_pts), "full": W_CITY},
            {"name": "语义相近", "score": round(sem_pts), "full": W_SEMANTIC},
            {"name": "薪资完整", "score": round(salary_pts), "full": W_SALARY},
        ],
    }


async def recommend_jobs(
    db: AsyncSession,
    user: User,
    *,
    limit: int = 10,
    exclude_ids: set[int] | None = None,
    candidate_pool: int = 200,
    extra_keywords: list[str] | None = None,
    use_cached_user_vector: bool = True,
) -> list[dict[str, Any]]:
    """为用户返回按适配分排序的岗位列表（含技能缺口与匹配原因）。

    - 先取最新 `candidate_pool` 个岗位作为候选（控制离线打分成本），逐个打分后按分数排序取前 limit。
    - 语义向量：优先复用已缓存的用户/岗位向量（可能是 Ollama 真实语义向量），否则现算哈希向量兜底，
      保证两边口径一致；与 recommend.py / portal.recommended-users 的策略一致。
    - 跨端临时画像应传 ``use_cached_user_vector=False``，避免误用网站账号先前缓存的旧画像向量。
    """
    exclude_ids = exclude_ids or set()

    rows = (
        await db.execute(
            select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(candidate_pool)
        )
    ).scalars().all()
    jobs = [j for j in rows if j.id not in exclude_ids]
    if not jobs:
        return []

    user_skills_norm = normalize_user_skills(user.skills if isinstance(user.skills, list) else [])

    # 用户向量：优先缓存的真实语义向量，否则哈希向量兜底
    user_stored = None
    if use_cached_user_vector:
        user_stored = (
            await db.execute(
                select(VectorRecord.vector, VectorRecord.backend).where(
                    VectorRecord.ref_type == "user", VectorRecord.ref_id == user.id
                )
            )
        ).first()

    def _is_semantic(backend: str | None) -> bool:
        return bool(backend) and backend != "hash"

    user_vec: list[float] | None
    user_backend: str | None
    if user_stored and user_stored[0] and _is_semantic(user_stored[1]):
        user_vec, user_backend = user_stored[0], user_stored[1]
    else:
        user_vec = vector_store.embed(
            vector_store.user_profile_text(user, extra_keywords=extra_keywords)
        )
        user_backend = "hash"

    # 批量取岗位缓存向量
    job_ids = [j.id for j in jobs]
    job_vecs: dict[int, tuple[list[float], str]] = {}
    if job_ids:
        vec_rows = (
            await db.execute(
                select(VectorRecord.ref_id, VectorRecord.vector, VectorRecord.backend).where(
                    VectorRecord.ref_type == "job", VectorRecord.ref_id.in_(job_ids)
                )
            )
        ).all()
        job_vecs = {rid: (vec, backend) for rid, vec, backend in vec_rows if vec}

    scored: list[dict[str, Any]] = []
    for job in jobs:
        cached = job_vecs.get(job.id)
        if (
            cached
            and _is_semantic(user_backend)
            and _is_semantic(cached[1])
            and len(cached[0]) == len(user_vec)
        ):
            job_vec = cached[0]
        else:
            # 与用户向量口径一致时才比较：用户是哈希则岗位也用哈希现算
            job_vec = vector_store.embed(
                " ".join([job.title or "", job.category or "", (job.description or "")[:300]])
            ) if user_backend == "hash" else None
        scored.append(
            score_job(
                user,
                job,
                user_skills_norm=user_skills_norm,
                user_vec=user_vec,
                job_vec=job_vec,
                extra_keywords=extra_keywords,
            )
        )

    scored.sort(key=lambda x: (x["match_score"], x["salary_max"] or 0), reverse=True)
    return scored[:limit]


async def match_single_job(db: AsyncSession, user: User, job: DwdJobPost) -> dict[str, Any]:
    """对单个岗位做「画像速配」，返回与 recommend_jobs 同结构的匹配详情。

    用于岗位详情页即时展示适配度与技能缺口（无需先建简历），与既有
    resume/match（针对某份简历的评分）互补。
    """
    user_skills_norm = normalize_user_skills(user.skills if isinstance(user.skills, list) else [])
    user_vec = vector_store.embed(vector_store.user_profile_text(user))
    job_vec = vector_store.embed(
        " ".join([job.title or "", job.category or "", (job.description or "")[:300]])
    )
    return score_job(
        user,
        job,
        user_skills_norm=user_skills_norm,
        user_vec=user_vec,
        job_vec=job_vec,
    )


async def analyze_skill_gap(
    db: AsyncSession,
    user: User,
    *,
    pool: int = 300,
    top_n: int = 12,
) -> dict[str, Any]:
    """技能缺口雷达：聚合用户目标方向的岗位，算出「市场最需要的技能」与「你最该补齐的技能」。

    - 目标方向优先：若填了目标岗位/专业，只统计与之相关的岗位（更贴近"你要投的市场"）；
      否则退化为全库最新岗位。
    - 需求热度 = 某技能在被统计岗位里出现的次数；技能缺口按需求热度倒序，指导学习优先级。
    - 覆盖率 = 你已具备技能的需求权重 / 全部需求权重（0~100）。
    """
    # 目标方向拆词：让「Java后端」能命中标题含「Java」或「后端」的岗位，避免整词过严
    direction_terms: list[str] = []
    for src in (user.target_position, user.major):
        if not src:
            continue
        for tok in vector_store.tokenize(src):
            if len(tok) >= 2 and tok not in direction_terms:
                direction_terms.append(tok)
        if src not in direction_terms:
            direction_terms.append(src)

    stmt = select(DwdJobPost)
    if direction_terms:
        clauses = []
        for term in direction_terms:
            like = f"%{term}%"
            clauses.append(or_(DwdJobPost.title.like(like), DwdJobPost.category.like(like)))
        stmt = stmt.where(or_(*clauses))
    rows = (await db.execute(stmt.order_by(DwdJobPost.created_at.desc()).limit(pool))).scalars().all()

    scoped = True
    if len(rows) < 3:
        # 方向岗位太少，退化为全库，保证雷达有数据
        scoped = False
        rows = (
            await db.execute(select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(pool))
        ).scalars().all()

    demand: Counter[str] = Counter()
    for job in rows:
        for sk in set(extract_job_skills(job)):
            demand[sk] += 1

    user_skills_norm = {_norm(s) for s in normalize_user_skills(user.skills if isinstance(user.skills, list) else [])}

    total_weight = sum(demand.values())
    have_weight = sum(cnt for sk, cnt in demand.items() if _norm(sk) in user_skills_norm)
    coverage = round(have_weight / total_weight * 100) if total_weight else 0

    ranked = demand.most_common()
    have = [
        {"skill": sk, "count": cnt}
        for sk, cnt in ranked
        if _norm(sk) in user_skills_norm
    ][:top_n]
    gap = [
        {"skill": sk, "count": cnt}
        for sk, cnt in ranked
        if _norm(sk) not in user_skills_norm
    ][:top_n]
    top_demanded = [
        {"skill": sk, "count": cnt, "has": _norm(sk) in user_skills_norm}
        for sk, cnt in ranked
    ][:top_n]

    return {
        "analyzed_jobs": len(rows),
        "scoped_to_direction": scoped and bool(direction_terms),
        "direction": user.target_position or user.major or "",
        "coverage": coverage,
        "top_demanded": top_demanded,
        "have": have,
        "gap": gap,
    }
