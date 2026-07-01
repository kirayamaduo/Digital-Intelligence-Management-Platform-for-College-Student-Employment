"""职业测评问卷（轻量版 · Holland 简化五维）"""

QUESTIONS = [
    {
        "id": "q1",
        "text": "你更享受哪类工作日常？",
        "options": [
            {"id": "a", "label": "写代码、做实验、解决技术难题", "scores": {"tech": 3, "analytic": 2}},
            {"id": "b", "label": "与人沟通、组织协调、推动项目", "scores": {"social": 3, "lead": 1}},
            {"id": "c", "label": "分析数据、发现规律、输出报告", "scores": {"analytic": 3, "tech": 1}},
            {"id": "d", "label": "创意设计、内容表达、视觉呈现", "scores": {"creative": 3}},
        ],
    },
    {
        "id": "q2",
        "text": "面对新问题，你通常？",
        "options": [
            {"id": "a", "label": "先查资料、拆解逻辑再动手", "scores": {"analytic": 2, "tech": 2}},
            {"id": "b", "label": "找有经验的人讨论，快速对齐", "scores": {"social": 2, "lead": 1}},
            {"id": "c", "label": "先做出原型，边做边改", "scores": {"creative": 2, "growth": 2}},
            {"id": "d", "label": "按成熟流程一步步来，降低风险", "scores": {"stable": 3}},
        ],
    },
    {
        "id": "q3",
        "text": "你理想的工作节奏是？",
        "options": [
            {"id": "a", "label": "节奏快、变化多、有挑战", "scores": {"growth": 3}},
            {"id": "b", "label": "稳定可预期、工作生活平衡", "scores": {"stable": 3}},
            {"id": "c", "label": "项目制冲刺与休整交替", "scores": {"growth": 1, "stable": 1, "lead": 1}},
            {"id": "d", "label": "自主安排，结果导向", "scores": {"creative": 1, "growth": 2}},
        ],
    },
    {
        "id": "q4",
        "text": "团队里你更常扮演？",
        "options": [
            {"id": "a", "label": "技术骨干 / 难题攻关", "scores": {"tech": 3}},
            {"id": "b", "label": "协调者 / 润滑剂", "scores": {"social": 3}},
            {"id": "c", "label": "策划者 / 定方向", "scores": {"lead": 3, "analytic": 1}},
            {"id": "d", "label": "执行者 / 把事落地", "scores": {"stable": 2, "social": 1}},
        ],
    },
    {
        "id": "q5",
        "text": "以下哪项最能描述你的成就感来源？",
        "options": [
            {"id": "a", "label": "做出好用的产品或系统", "scores": {"tech": 2, "creative": 1}},
            {"id": "b", "label": "帮团队/客户解决实际问题", "scores": {"social": 2, "lead": 1}},
            {"id": "c", "label": "用数据证明判断是对的", "scores": {"analytic": 3}},
            {"id": "d", "label": "获得认可、晋升或稳定保障", "scores": {"stable": 2, "lead": 1}},
        ],
    },
    {
        "id": "q6",
        "text": "你对「不确定性」的态度？",
        "options": [
            {"id": "a", "label": "兴奋，愿意尝试新方向", "scores": {"growth": 3, "creative": 1}},
            {"id": "b", "label": "谨慎，但可接受合理风险", "scores": {"growth": 1, "stable": 1}},
            {"id": "c", "label": "偏好确定的路径（如考公、大厂稳定岗）", "scores": {"stable": 3}},
            {"id": "d", "label": "看回报，高风险高回报也可", "scores": {"growth": 2, "lead": 2}},
        ],
    },
    {
        "id": "q7",
        "text": "你更倾向的工作环境？",
        "options": [
            {"id": "a", "label": "互联网 / 科技公司", "scores": {"tech": 2, "growth": 2}},
            {"id": "b", "label": "金融 / 咨询 / 专业服务", "scores": {"analytic": 2, "stable": 1}},
            {"id": "c", "label": "国企 / 事业单位 / 公共服务", "scores": {"stable": 3, "social": 1}},
            {"id": "d", "label": "创业团队 / 灵活就业", "scores": {"growth": 2, "creative": 2, "lead": 1}},
        ],
    },
    {
        "id": "q8",
        "text": "未来 3 年你最想优先提升？",
        "options": [
            {"id": "a", "label": "专业技术深度", "scores": {"tech": 3}},
            {"id": "b", "label": "沟通表达与领导力", "scores": {"social": 2, "lead": 2}},
            {"id": "c", "label": "行业认知与商业思维", "scores": {"analytic": 2, "lead": 1}},
            {"id": "d", "label": "作品集 / 个人品牌", "scores": {"creative": 2, "growth": 2}},
        ],
    },
    {
        "id": "q9",
        "text": "课程作业或项目里，你最投入的环节是？",
        "options": [
            {"id": "a", "label": "把核心功能 / 算法真正跑起来", "scores": {"tech": 3, "growth": 1}},
            {"id": "b", "label": "调研需求、梳理逻辑、写清楚文档", "scores": {"analytic": 2, "stable": 1}},
            {"id": "c", "label": "分工协调、对接老师与同学", "scores": {"social": 2, "lead": 2}},
            {"id": "d", "label": "界面、海报、汇报呈现等表达环节", "scores": {"creative": 3}},
        ],
    },
    {
        "id": "q10",
        "text": "你更看重一份工作的哪一点？",
        "options": [
            {"id": "a", "label": "能持续学到硬技能、有成长空间", "scores": {"growth": 2, "tech": 1}},
            {"id": "b", "label": "收入稳定、保障好、可长期", "scores": {"stable": 3}},
            {"id": "c", "label": "能影响他人、带团队拿结果", "scores": {"lead": 2, "social": 1}},
            {"id": "d", "label": "有自由发挥和创造空间", "scores": {"creative": 2, "growth": 1}},
        ],
    },
    {
        "id": "q11",
        "text": "遇到一份枯燥但重要的任务，你会？",
        "options": [
            {"id": "a", "label": "拆成步骤，按部就班稳稳做完", "scores": {"stable": 3}},
            {"id": "b", "label": "想办法用工具 / 脚本提效", "scores": {"tech": 2, "analytic": 1}},
            {"id": "c", "label": "拉上同伴一起，边做边交流", "scores": {"social": 2}},
            {"id": "d", "label": "先做完关键部分，剩下灵活处理", "scores": {"growth": 1, "lead": 1}},
        ],
    },
    {
        "id": "q12",
        "text": "你阅读或关注的内容更偏向？",
        "options": [
            {"id": "a", "label": "技术文档、开源项目、工程实践", "scores": {"tech": 3}},
            {"id": "b", "label": "行业报告、数据分析、商业案例", "scores": {"analytic": 3}},
            {"id": "c", "label": "人物故事、沟通管理、社会话题", "scores": {"social": 2, "lead": 1}},
            {"id": "d", "label": "设计、文创、内容创作类", "scores": {"creative": 3}},
        ],
    },
    {
        "id": "q13",
        "text": "做选择时，你更依赖？",
        "options": [
            {"id": "a", "label": "数据和事实，量化对比", "scores": {"analytic": 3}},
            {"id": "b", "label": "经验直觉与对人的判断", "scores": {"social": 2, "lead": 1}},
            {"id": "c", "label": "可行性与风险，求稳妥", "scores": {"stable": 2, "analytic": 1}},
            {"id": "d", "label": "兴趣和新鲜感，敢于试错", "scores": {"growth": 2, "creative": 1}},
        ],
    },
    {
        "id": "q14",
        "text": "理想中毕业 1-2 年后的你，更可能是？",
        "options": [
            {"id": "a", "label": "在团队里能独立啃下技术任务的人", "scores": {"tech": 2, "growth": 1}},
            {"id": "b", "label": "能用数据和分析支撑决策的人", "scores": {"analytic": 2, "lead": 1}},
            {"id": "c", "label": "能推动项目、协调多方的人", "scores": {"lead": 2, "social": 1}},
            {"id": "d", "label": "有稳定岗位、生活有节奏的人", "scores": {"stable": 3}},
        ],
    },
    {
        "id": "q15",
        "text": "如果要在简历上突出一个标签，你希望是？",
        "options": [
            {"id": "a", "label": "技术扎实 / 工程能力强", "scores": {"tech": 3}},
            {"id": "b", "label": "逻辑清晰 / 数据驱动", "scores": {"analytic": 3}},
            {"id": "c", "label": "沟通到位 / 组织协调", "scores": {"social": 2, "lead": 1}},
            {"id": "d", "label": "有创意 / 作品能打", "scores": {"creative": 3}},
        ],
    },
]

DIMENSION_LABELS = {
    "tech": "技术实践",
    "analytic": "分析研究",
    "social": "沟通协作",
    "creative": "创意表达",
    "lead": "领导统筹",
    "stable": "稳定保障",
    "growth": "成长挑战",
}

DIRECTION_RULES = [
    {"key": "tech_dev", "name": "技术研发", "weights": {"tech": 3, "analytic": 1, "growth": 1}},
    {"key": "data", "name": "数据分析", "weights": {"analytic": 3, "tech": 1}},
    {"key": "product_ops", "name": "产品 / 运营", "weights": {"social": 2, "analytic": 1, "lead": 1}},
    {"key": "marketing", "name": "市场 / 销售", "weights": {"social": 3, "creative": 1, "lead": 1}},
    {"key": "public_stable", "name": "公职 / 稳定型岗位", "weights": {"stable": 3, "social": 1}},
    {"key": "creative", "name": "设计 / 内容创作", "weights": {"creative": 3, "growth": 1}},
]


def compute_scores(answers: dict[str, str]) -> tuple[dict[str, int], list, list]:
    """根据作答计算维度分与推荐方向。"""
    dims: dict[str, int] = {k: 0 for k in DIMENSION_LABELS}
    for q in QUESTIONS:
        chosen = answers.get(q["id"])
        if not chosen:
            continue
        opt = next((o for o in q["options"] if o["id"] == chosen), None)
        if not opt:
            continue
        for k, v in (opt.get("scores") or {}).items():
            dims[k] = dims.get(k, 0) + v

    max_dim = max(dims.values()) if dims else 1
    dimensions = [
        {"key": k, "name": DIMENSION_LABELS[k], "score": v, "full": max_dim}
        for k, v in sorted(dims.items(), key=lambda x: -x[1])
        if v > 0
    ]

    directions = []
    for rule in DIRECTION_RULES:
        s = sum(dims.get(k, 0) * w for k, w in rule["weights"].items())
        directions.append({"key": rule["key"], "name": rule["name"], "score": s})
    directions.sort(key=lambda x: -x["score"])
    top = directions[:3]
    return dims, dimensions, top
