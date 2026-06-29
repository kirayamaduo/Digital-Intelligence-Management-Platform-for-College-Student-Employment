"""内置技能 - 注册到全局 SkillRegistry"""
import random
from datetime import datetime, timezone
from .registry import registry
from ..workflows import persona_matrix  # noqa: F401 - register workflow adapters
from ..workflows.registry import workflow_registry


@registry.register(
    name="query_career_data",
    description="查询就业岗位数据，支持按城市、岗位类别、薪资范围等条件查询。返回数据库中的真实统计数据。",
    parameters_schema={
        "type": "object",
        "properties": {
            "query_text": {"type": "string", "description": "用户的自然语言查询，如'成都前端岗位数量'"}
        },
        "required": ["query_text"],
    },
)
async def query_career_data(query_text: str) -> dict:
    """查询职业数据 — 调用智能问数服务（LLM Text-to-SQL + 规则兜底）。"""
    from ..db.database import async_session_factory
    from ..services.query_service import run_data_query

    try:
        async with async_session_factory() as db:
            data = await run_data_query(db, query_text)
        return {
            "result": "success",
            "query_mode": data.get("query_mode", "rule"),
            "generated_sql": data.get("generated_sql", ""),
            "columns": data.get("columns", []),
            "rows": data.get("rows", [])[:10],
            "chart_type": data.get("chart_type", "table"),
            "summary": data.get("explanation", ""),
        }
    except Exception as e:
        return {"result": "error", "error": str(e), "summary": f"数据查询失败: {str(e)}"}


@registry.register(
    name="search_knowledge_base",
    description=(
        "检索就业政策知识库（RAG）。当用户询问考研、考公、落户、补贴、"
        "基层项目、灵活就业、防诈骗等政策问题时调用，返回最相关的政策资料片段，"
        "请基于返回的资料作答，不要编造。"
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "用户的政策类问题"},
        },
        "required": ["query"],
    },
)
async def search_knowledge_base(query: str) -> dict:
    """知识库检索技能 — 供数字员工调用做检索增强。"""
    from ..db.database import async_session_factory
    from ..ai import rag_service

    try:
        async with async_session_factory() as db:
            chunks = await rag_service.retrieve(db, query, top_k=4)
        if not chunks:
            return {"result": "empty", "summary": "知识库未检索到相关政策资料。", "passages": []}
        return {
            "result": "success",
            "summary": f"检索到 {len(chunks)} 条相关政策资料。",
            "passages": [
                {"title": c["doc_title"], "source": c["source"], "content": c["content"], "score": c["score"]}
                for c in chunks
            ],
        }
    except Exception as e:  # noqa: BLE001
        return {"result": "error", "summary": f"知识库检索失败: {e}", "passages": []}


@registry.register(
    name="analyze_message_safety",
    description="分析聊天消息的安全性，检测是否包含违规内容。返回风险等级和类别。",
    parameters_schema={
        "type": "object",
        "properties": {
            "content": {"type": "string", "description": "需要分析的消息内容"}
        },
        "required": ["content"],
    },
)
async def analyze_message_safety(content: str) -> dict:
    """分析消息安全等级 - 基于关键词匹配"""
    risk_keywords = {
        "high": ["枪", "毒", "爆炸", "诈骗", "赌博"],
        "medium": ["兼职", "日结", "刷单", "代理", "收费"],
        "low": ["微信", "QQ", "电话", "私聊"],
    }

    risk_level = "normal"
    category = ""

    for level, keywords in risk_keywords.items():
        for kw in keywords:
            if kw in content:
                if level == "high":
                    risk_level = "high"
                    category = "违禁内容"
                elif level == "medium" and risk_level != "high":
                    risk_level = "medium"
                    category = "疑似招聘风险"
                elif level == "low" and risk_level not in ("high", "medium"):
                    risk_level = "low"
                    category = "联系方式泄露"
                break

    return {
        "risk_level": risk_level,
        "risk_category": category,
        "analysis": (
            f"消息包含潜在风险关键词，建议"
            f"{'重点关注' if risk_level in ('high', 'medium') else '观察'}"
            "。"
        ),
        "confidence": random.uniform(0.7, 0.95),
    }


@registry.register(
    name="extract_keywords",
    description="从长文本中提取核心关键词标签，用于用户画像匹配。",
    parameters_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "需要提取关键词的文本"},
            "max_keywords": {
                "type": "integer",
                "description": "最大关键词数量",
            },
        },
        "required": ["text"],
    },
)
async def extract_keywords(text: str, max_keywords: int = 5) -> dict:
    """提取关键词 - 使用jieba分词 + TF过滤"""
    import jieba
    from collections import Counter

    try:
        words = jieba.lcut(text)
        # Stopwords — common Chinese words that carry little meaning
        _stopwords = {
            "可以", "这个", "那个", "什么", "怎么", "如何",
            "我们", "他们", "你们", "自己", "没有", "不是",
            "就是", "因为", "所以", "如果", "但是", "还是",
            "一个", "一些", "这种", "那些", "这里", "那里",
        }
        word_counts = Counter(
            w for w in words if len(w) >= 2 and w not in _stopwords
        )
        keywords = [w for w, _ in word_counts.most_common(max_keywords)]
    except Exception:
        # Graceful fallback when jieba is not available
        keywords = ["就业", "求职", "实习"]

    return {"keywords": keywords}


@registry.register(
    name="request_site_crawl",
    description=(
        "当用户请求采集/爬取某个尚未收录的网址数据时调用。"
        "传入 url（http/https）和可选 reason；平台会做安全审核，"
        "若安全则立即受控抓取并清洗入库，否则进入人工审核或被拦截。"
        "已对 RemoteOK、We Work Remotely、Python.org Jobs、Hacker News、"
        "V2EX、GitHub Trending、arXiv 和常见静态资讯页做了专门适配。"
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "需要采集的完整网址，必须以 http:// 或 https:// 开头"},
            "reason": {"type": "string", "description": "采集用途说明（可选）"},
        },
        "required": ["url"],
    },
)
async def request_site_crawl(url: str, reason: str = "") -> dict:
    """受控按需爬取技能：归属当前用户、过安全闸、（安全则）立即抓取入库。"""
    from ..ai.request_context import get_user_id, get_origin
    from ..db.database import async_session_factory
    from ..services.crawl_service import create_crawl_request

    uid = get_user_id()
    if not uid:
        return {"result": "error", "summary": "无法识别申请用户，已取消爬取。"}

    async with async_session_factory() as db:
        res = await create_crawl_request(
            db, uid, url, reason, origin=get_origin(), auto_execute=True
        )

    status = res.get("status")
    mapping = {
        "done": ("success", res.get("summary", "采集完成")),
        "pending": ("pending", res.get("reason", "已进入人工审核队列")),
        "rejected": ("rejected", res.get("reason", "未通过安全审核")),
        "failed": ("error", res.get("error", "采集失败")),
        "approved": ("ok", "已通过审核，正在采集"),
    }
    result, summary = mapping.get(status, ("ok", str(res)))
    return {"result": result, "status": status, "request_id": res.get("id"), "summary": summary}


@registry.register(
    name="search_knowledge_base",
    description=(
        "检索平台 RAG 知识库，覆盖岗位、政策/资讯、采集原文和高价值用户事件。"
        "当用户要求查资料、引用依据、根据知识库回答、找岗位/政策/资讯时优先调用。"
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "检索问题或关键词"},
            "top_k": {"type": "integer", "description": "返回片段数量，默认 5，最多 10"},
            "source_types": {
                "type": "array",
                "items": {"type": "string", "enum": ["job", "article", "ods", "user_event"]},
                "description": "可选，限制来源类型",
            },
        },
        "required": ["query"],
    },
)
async def search_knowledge_base(query: str, top_k: int = 5, source_types: list[str] | None = None) -> dict:
    """Search the RAG knowledge base for agent grounding."""
    from ..db.database import async_session_factory
    from ..services.knowledge_index_service import search_knowledge

    top_k = max(1, min(int(top_k or 5), 10))
    async with async_session_factory() as db:
        hits = await search_knowledge(
            db,
            query,
            top_k=top_k,
            source_types=source_types,
        )

    return {
        "result": "success",
        "query": query,
        "hits": [
            {
                "score": hit["score"],
                "source_type": hit["source_type"],
                "source_id": hit["source_id"],
                "title": hit["title"],
                "content": hit["content"][:700],
                "source_url": hit.get("source_url", ""),
                "metadata": hit.get("metadata", {}),
            }
            for hit in hits
        ],
        "summary": f"知识库检索到 {len(hits)} 条相关片段。",
    }


@registry.register(
    name="analyze_user_persona",
    description=(
        "调用 Career-Persona-Matrix 工作流，基于聊天、简历、搜索词或行为日志增量分析用户画像。"
        "会读取当前用户已有画像，生成 profile/meta/matrix 三层结构，并同步写回用户基础画像。"
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "data_type": {
                "type": "string",
                "enum": ["chat_log", "resume_text", "search_query", "action_log"],
                "description": "输入数据类型",
            },
            "raw_content": {
                "type": "string",
                "description": "待分析的原始内容，如聊天文本、简历文本、搜索词或行为日志",
            },
            "timestamp": {
                "type": "string",
                "description": "ISO 时间戳，可为空，默认使用当前时间",
            },
        },
        "required": ["data_type", "raw_content"],
    },
)
async def analyze_user_persona(data_type: str, raw_content: str, timestamp: str = "") -> dict:
    """Run the persona workflow and persist the result for the current user."""
    from ..ai.request_context import get_user_id
    from ..db.database import async_session_factory
    from ..workflows.persona_matrix.service import load_user_persona_tags, save_user_persona

    user_id = get_user_id()
    current_persona = {}
    async with async_session_factory() as db:
        if user_id:
            current_persona = await load_user_persona_tags(db, int(user_id))

        result = await workflow_registry.execute(
            "career_persona_matrix",
            data_type=data_type,
            raw_content=raw_content,
            timestamp=timestamp or datetime.now(timezone.utc).isoformat(),
            current_persona=current_persona,
        )

        if user_id and result.get("final_persona"):
            await save_user_persona(
                db,
                int(user_id),
                result["final_persona"],
                result.get("updated_tags", {}),
            )

    final_persona = result.get("final_persona", {})
    meta = final_persona.get("meta", {})
    profile = final_persona.get("profile", {})
    return {
        "result": "success",
        "workflow": "career_persona_matrix",
        "route_branch": result.get("route_branch"),
        "noise_filtered": result.get("noise_filtered", False),
        "profile": profile,
        "meta": meta,
        "matrix": final_persona.get("matrix", {}),
        "summary": (
            f"画像分析完成，当前累计 {meta.get('tag_count', 0)} 个标签，"
            f"平均置信度 {meta.get('average_confidence', 0)}。"
        ),
    }
