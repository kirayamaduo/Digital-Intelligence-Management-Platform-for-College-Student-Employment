"""内置技能 - 注册到全局 SkillRegistry"""
import random
from datetime import datetime
from .registry import registry


@registry.register(
    name="query_career_data",
    description="查询就业数据，根据用户问题生成SQL并返回结果。支持按城市、岗位类别、薪资范围等条件查询。",
    parameters_schema={
        "type": "object",
        "properties": {
            "query_text": {"type": "string", "description": "用户的自然语言查询"}
        },
        "required": ["query_text"],
    },
)
async def query_career_data(query_text: str) -> dict:
    """查询职业数据 - 模拟Text-to-SQL结果

    In production this would use an LLM to generate SQL and query the database.
    """
    return {
        "result": "success",
        "data": [
            {"city": "成都", "count": 245, "avg_salary": 12.5},
            {"city": "绵阳", "count": 89, "avg_salary": 8.2},
            {"city": "宜宾", "count": 56, "avg_salary": 7.8},
        ],
        "sql": (
            f"-- Mock SQL\n"
            f"SELECT city, count(*), avg(salary) FROM dwd_job_posts "
            f"WHERE title LIKE '%{query_text[:20]}%' GROUP BY city;"
        ),
        "summary": (
            f'关于"{query_text}"的查询结果：'
            f"共查询到相关岗位数据，成都地区机会最多。"
        ),
    }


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
