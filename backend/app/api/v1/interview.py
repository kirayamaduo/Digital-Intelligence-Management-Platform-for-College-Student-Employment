"""AI 模拟面试路由 — /api/v1/interview

自适应多面试官面试（对标开源 AI 面试官项目的体验，使用本项目 Python/Vue 技术栈实现）：
- 面试官「人格矩阵」+ 多模式：标准面试 / 压力面试 / 老板面试，可选严厉或温和风格；
- 支持中文与英文（外语口语）两种面试语言；
- 每次回答后由面试官「即时点评」（打分 + 指出问题 + 乱答/跑题时直接纠正）；
- 根据回答质量自适应决定「深挖追问 / 换维度 / 收尾」，问题真正基于回答；
- 题目数量动态（MIN~MAX），可随时主动结束并出报告；
- 技术岗穿插「代码实操题」，由面试官评审思路与正确性；
- 可接收前端摄像头「行为分析」数据并纳入报告；
- 可一键把整场面试转成简历素材。
所有接口需登录。
"""

import json
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import InterviewSession, DwdJobPost, User
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...services.knowledge_index_service import search_knowledge
from ...services.user_event_service import record_user_event
from ...services.workflow_service import record_business_workflow_run

router = APIRouter(prefix="/api/v1/interview", tags=["模拟面试"])

# ---- 面试官人格矩阵 ----
HR = {"key": "hr", "name": "HR 面试官", "focus": "求职动机、职业稳定性、综合素质与沟通表达"}
TECH = {"key": "tech", "name": "专业面试官", "focus": "专业知识深度、项目经历与解决问题的能力"}
DIRECTOR = {"key": "director", "name": "业务总监", "focus": "业务理解、职业规划、抗压能力与团队协作"}
BOSS = {"key": "boss", "name": "老板 / 创始人", "focus": "商业价值、格局视野、资源判断、抗压与担当"}
ALL_PERSONAS = {p["key"]: p for p in (HR, TECH, DIRECTOR, BOSS)}

# ---- 面试模式 → 面试官阵容 ----
MODE_PANELS = {
    "standard": [HR, TECH, DIRECTOR],
    "pressure": [HR, TECH, DIRECTOR],
    "boss": [BOSS, DIRECTOR, TECH],
}
MODE_LABELS = {"standard": "标准面试", "pressure": "压力面试", "boss": "老板面试"}

# 动态题数
MIN_QUESTIONS = 4
MAX_QUESTIONS = 10

TECH_KEYWORDS = (
    "开发", "工程师", "算法", "前端", "后端", "全栈", "数据", "测试", "运维",
    "嵌入", "架构", "程序", "软件", "python", "java", "c++", "golang", "go ",
    "机器学习", "深度学习", "ai", "大模型", "爬虫", "developer", "engineer",
)


def _is_technical(position: str) -> bool:
    p = (position or "").lower()
    return any(k in p for k in TECH_KEYWORDS)


def _normalize_cfg(mode: str, style: str, language: str) -> dict:
    mode = mode if mode in MODE_PANELS else "standard"
    style = style if style in ("strict", "friendly") else "friendly"
    language = "en" if language == "en" else "zh"
    return {
        "mode": mode,
        "style": style,
        "language": language,
        "personas": MODE_PANELS[mode],
    }


def _read_cfg(s: InterviewSession) -> dict:
    """从会话读取面试配置，兼容旧会话（panel 为 list）。"""
    p = s.panel
    if isinstance(p, dict) and p.get("personas"):
        cfg = dict(p)
        cfg.setdefault("mode", "standard")
        cfg.setdefault("style", "friendly")
        cfg.setdefault("language", "zh")
        return cfg
    return {"mode": "standard", "style": "friendly", "language": "zh",
            "personas": p if isinstance(p, list) and p else MODE_PANELS["standard"], "behavior": None}


def _persona_by_key(cfg: dict, key: str | None) -> dict:
    for p in cfg.get("personas", []):
        if p.get("key") == key:
            return p
    return ALL_PERSONAS.get(key, cfg.get("personas", [HR])[0])


def _next_persona(cfg: dict, last_key: str | None) -> dict:
    personas = cfg.get("personas") or [HR]
    keys = [p["key"] for p in personas]
    if last_key not in keys:
        return personas[0]
    return personas[(keys.index(last_key) + 1) % len(personas)]


def _style_tone(cfg: dict) -> str:
    bits = []
    mode, style = cfg.get("mode"), cfg.get("style")
    if mode == "pressure":
        bits.append("本场为压力面试：你节奏快、追问犀利，会针对回答中的漏洞穷追不舍，制造适度压力以考察抗压能力。")
    elif mode == "boss":
        bits.append("本场为老板面试：你以公司老板/创始人的视角发问，关注候选人能否为业务创造价值，问题直接、宏观、有压迫感。")
    if style == "strict":
        bits.append("你要求严格、评分从严、不轻易满意。")
    else:
        bits.append("你友好、以鼓励为主，但依然专业、客观。")
    return " ".join(bits)


def _lang_directive(cfg: dict) -> str:
    if cfg.get("language") == "en":
        return ("Conduct this interview in ENGLISH. All of your output (questions, comments, "
                "corrections, report text values) MUST be in English. Keep any JSON keys exactly as specified.")
    return ""


def _code_already_asked(transcript: list[dict]) -> bool:
    return any(t.get("qtype") == "code" for t in transcript if t.get("role") == "interviewer")


def _interviewer_turns(transcript: list[dict]) -> list[dict]:
    return [t for t in transcript if t.get("role") == "interviewer"]


def _last_interviewer(transcript: list[dict]) -> dict | None:
    ivs = _interviewer_turns(transcript)
    return ivs[-1] if ivs else None


class StartBody(BaseModel):
    target_position: str = Field("", max_length=120)
    job_id: int | None = None
    mode: str = Field("standard", max_length=20)
    style: str = Field("friendly", max_length=20)
    language: str = Field("zh", max_length=8)


class AnswerBody(BaseModel):
    answer: str = Field(..., min_length=1, max_length=8000)
    behavior: dict | None = None


class FinishBody(BaseModel):
    behavior: dict | None = None


async def _job_context(db: AsyncSession, job_id: int | None) -> str:
    if not job_id:
        return ""
    job = await db.get(DwdJobPost, job_id)
    if not job:
        return ""
    return (
        f"目标岗位：{job.title} @ {job.company}（{job.city}）；"
        f"学历要求 {job.education or '不限'}，经验要求 {job.experience or '不限'}。"
        f"岗位要求摘要：{(job.description or '')[:300]}"
    )


async def _user_profile_context(db: AsyncSession, user_id: int) -> str:
    user = await db.get(User, user_id)
    if not user:
        return ""
    skills = "、".join(str(s) for s in (user.skills or [])[:8]) if isinstance(user.skills, list) else ""
    parts = [
        f"专业：{user.major}" if user.major else "",
        f"目标城市：{user.target_city}" if user.target_city else "",
        f"目标岗位：{user.target_position}" if user.target_position else "",
        f"当前阶段：{user.current_stage}" if user.current_stage else "",
        f"技能：{skills}" if skills else "",
    ]
    text = "；".join(p for p in parts if p)
    return f"候选人画像：{text}。" if text else ""


def _history_text(transcript: list[dict], limit: int = 10) -> str:
    recent = transcript[-limit:]
    lines = []
    for t in recent:
        if t.get("role") == "interviewer":
            who = t.get("interviewer") or "面试官"
            tag = "（代码题）" if t.get("qtype") == "code" else ""
            lines.append(f"{who}{tag}：{t.get('content', '')}")
        else:
            lines.append(f"候选人：{t.get('content', '')}")
    return "\n".join(lines)


def _behavior_text(behavior: dict | None, language: str = "zh") -> str:
    if not isinstance(behavior, dict) or not behavior:
        return ""
    fp = behavior.get("face_present_ratio")
    dom = behavior.get("dominant_expression")
    smile = behavior.get("smile_ratio")
    tense = behavior.get("tense_ratio")
    parts = []
    if language == "en":
        if fp is not None:
            parts.append(f"on-camera / eye-contact ratio about {round(float(fp) * 100)}%")
        if dom:
            parts.append(f"dominant expression was {dom}")
        if smile is not None:
            parts.append(f"positive/smiling expressions about {round(float(smile) * 100)}%")
        if tense is not None:
            parts.append(f"tense/negative expressions about {round(float(tense) * 100)}%")
        return "; ".join(parts)
    if fp is not None:
        parts.append(f"出镜/正视镜头时间占比约 {round(float(fp) * 100)}%")
    if dom:
        parts.append(f"主要表情为 {dom}")
    if smile is not None:
        parts.append(f"微笑/积极表情占比约 {round(float(smile) * 100)}%")
    if tense is not None:
        parts.append(f"紧张/消极表情占比约 {round(float(tense) * 100)}%")
    return "；".join(parts)


async def _gen_question(
    position: str,
    job_ctx: str,
    persona: dict,
    transcript: list[dict],
    cfg: dict,
    *,
    mode: str = "next",
    hint: str = "",
    qtype: str = "text",
) -> str:
    history = _history_text(transcript)
    pos = position or "该岗位"
    tone = _style_tone(cfg)
    lang = _lang_directive(cfg)

    if qtype == "code":
        prompt = (
            f"你是「{persona['name']}」，正在面试应聘「{pos}」的应届毕业生。{tone}\n{lang}\n"
            f"{job_ctx}\n\n已有对话：\n{history or '（面试刚开始）'}\n\n"
            "请出【一道】与该岗位匹配、难度适中的代码实操题（算法或编程小题），"
            "题面清晰、给出输入输出或具体任务，便于候选人直接写代码或伪代码作答。"
            "题目控制在 4 行以内，只输出题目本身，不要给出答案、提示或编号。"
        )
    elif mode == "follow_up":
        prompt = (
            f"你是「{persona['name']}」，正在面试应聘「{pos}」的应届毕业生。你考察的维度是：{persona['focus']}。{tone}\n{lang}\n"
            f"{job_ctx}\n\n已有对话：\n{history}\n\n"
            f"请【紧扣候选人上一轮的回答】继续追问一个更深入、更具体的问题"
            f"{('（追问方向：' + hint + '）') if hint else ''}，"
            "以验证其回答的真实性与深度，或澄清其中模糊、矛盾、跑题之处。"
            "只输出问题本身，不要任何前缀、解释或编号。"
        )
    else:
        prompt = (
            f"你是「{persona['name']}」，正在面试应聘「{pos}」的应届毕业生。你负责考察的维度是：{persona['focus']}。{tone}\n{lang}\n"
            f"{job_ctx}\n\n已有对话：\n{history or '（面试刚开始）'}\n\n"
            "请基于你的考察维度，向候选人提出【一个】简洁、具体、有区分度的新问题，尽量不与已问过的问题重复。"
            "只输出问题本身，不要任何前缀、解释或编号。"
        )

    raw = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.7, source="interview")
    q = (raw or "").strip()
    if qtype != "code":
        lines = [ln.strip() for ln in q.split("\n") if ln.strip()]
        # 跳过“好的/这是一个问题：”这类前言行
        while len(lines) > 1 and (lines[0].endswith((":", "：")) or len(lines[0]) < 8):
            lines.pop(0)
        q = lines[0] if lines else ""
        q = re.sub(r"^(问题[:：]?|Q[:：]?|Question[:：]?|\d+[\.、)]\s*)", "", q).strip()
        q = q.strip("\"“”")
    if not q or (qtype != "code" and len(q) > 340):
        q = _fallback_question(persona, position, len(_interviewer_turns(transcript)), qtype, cfg.get("language", "zh"))
    return q


def _fallback_question(persona: dict, position: str, qno: int, qtype: str = "text", language: str = "zh") -> str:
    pos = position or ("this role" if language == "en" else "这个岗位")
    if qtype == "code":
        return ("Write a function that returns the most frequent element in an integer array; "
                "explain your approach and time complexity."
                if language == "en"
                else "请写一个函数：给定一个整数数组，返回其中出现次数最多的元素；说明思路与时间复杂度。")
    if language == "en":
        bank = {
            "hr": [f"Please give a brief self-introduction and tell me why you applied for {pos}.", "What career goals do you hope to reach in the next three years?"],
            "tech": ["Walk me through a project you are most proud of, your role and the key problem you solved.", "Give an example where you used your core skills to solve a real problem."],
            "director": [f"If you join us as {pos} and strongly disagree with a colleague, how would you handle it?", "How do you cope with high pressure and multiple parallel tasks?"],
            "boss": [f"If you were to own the {pos} business, how would you create value for the company?", "What do you think makes you irreplaceable?"],
        }
        qs = bank.get(persona["key"], ["Tell me about your strengths and weaknesses."])
        return qs[qno % len(qs)]
    bank = {
        "hr": [f"请先做个简短的自我介绍，并说说你为什么应聘{pos}？", "你期望未来 3 年达到什么职业目标？"],
        "tech": ["请介绍一个你最有成就感的项目，说明你的角色与解决的关键问题。", "举一个你用核心技能解决实际问题的例子。"],
        "director": [f"入职{pos}后与同事意见严重分歧，你会如何处理？", "面对高压多任务，你有哪些应对方法？"],
        "boss": [f"如果让你负责{pos}相关业务，你打算如何为公司创造价值？", "你认为自己最大的不可替代性是什么？"],
    }
    qs = bank.get(persona["key"], ["请谈谈你的优势与不足。"])
    return qs[qno % len(qs)]


async def _evaluate_answer(
    position: str, job_ctx: str, persona: dict, question: str, answer: str, cfg: dict, *, qtype: str = "text",
) -> dict:
    pos = position or "该岗位"
    tone = _style_tone(cfg)
    lang = _lang_directive(cfg)
    code_hint = (
        "这是一道代码实操题，请重点评估：思路是否正确、能否处理边界、时间/空间复杂度、代码是否可运行。"
        if qtype == "code" else ""
    )
    prompt = (
        f"你是「{persona['name']}」，正在面试应聘「{pos}」的应届毕业生，考察维度：{persona['focus']}。{tone}\n{lang}\n"
        f"{job_ctx}\n{code_hint}\n"
        f"你刚提出的问题是：{question}\n候选人的回答是：{answer}\n\n"
        "请像真实面试官一样，对这次回答做简短点评并判断下一步。"
        "若候选人回答空洞、答非所问、明显敷衍或胡乱作答，必须在 correction 中明确指出问题并给出正确方向，不要客气。\n"
        "只输出如下 JSON：\n"
        '{"score": 0-100整数, "comment": "一句话点评亮点或不足", '
        '"correction": "若回答跑题/错误/敷衍则给出纠正或正确思路，回答尚可则留空字符串", '
        '"off_topic": true/false, "decision": "follow_up 或 next 或 wrap_up"}\n'
        "decision：follow_up=值得就这点继续深挖；next=该维度问清了，换维度；wrap_up=信息已足够可收尾。"
        "点评要对应候选人真实回答，不要泛泛而谈。只输出 JSON。"
    )
    raw = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.35, source="interview")
    parsed = _safe_parse_json(raw)
    if not parsed:
        return {"score": None, "comment": (raw or "").strip()[:160], "correction": "", "off_topic": False, "decision": "next"}
    decision = str(parsed.get("decision", "next")).strip().lower()
    if decision not in ("follow_up", "next", "wrap_up"):
        decision = "next"
    return {
        "score": _coerce_int(parsed.get("score")),
        "comment": str(parsed.get("comment", "")).strip()[:240],
        "correction": str(parsed.get("correction", "")).strip()[:300],
        "off_topic": bool(parsed.get("off_topic", False)),
        "decision": decision,
    }


def _session_public(s: InterviewSession) -> dict:
    cfg = _read_cfg(s)
    return {
        "id": s.id,
        "target_position": s.target_position,
        "status": s.status,
        "mode": cfg.get("mode"),
        "mode_label": MODE_LABELS.get(cfg.get("mode"), "标准面试"),
        "style": cfg.get("style"),
        "language": cfg.get("language"),
        "transcript": s.transcript,
        "turn_index": s.turn_index,
        "total_turns": s.total_turns,
        "report": s.report,
        "overall_score": s.overall_score,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _progress(transcript: list[dict], persona: dict, cfg: dict, qtype: str = "text") -> dict:
    asked = len(_interviewer_turns(transcript))
    return {
        "current": asked,
        "min": MIN_QUESTIONS,
        "max": MAX_QUESTIONS,
        "adaptive": True,
        "interviewer": persona["name"],
        "focus": persona["focus"],
        "qtype": qtype,
        "mode": cfg.get("mode"),
        "mode_label": MODE_LABELS.get(cfg.get("mode"), "标准面试"),
        "language": cfg.get("language"),
    }


@router.post("/start", response_model=ApiResponse)
async def start_interview(
    body: StartBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """发起一场自适应模拟面试，返回第一位面试官的问题。"""
    uid = int(current_user["sub"])
    position = body.target_position.strip()
    cfg = _normalize_cfg(body.mode, body.style, body.language)
    cfg["behavior"] = None

    job_ctx = await _job_context(db, body.job_id)
    profile_ctx = await _user_profile_context(db, uid)
    if not position and body.job_id:
        job = await db.get(DwdJobPost, body.job_id)
        if job:
            position = job.title
    if profile_ctx:
        job_ctx = f"{profile_ctx}\n{job_ctx}".strip()

    # 注入「岗位要求技能 vs 候选人技能缺口」，让面试官定向考察缺口能力
    if body.job_id:
        from ...models.models import User as _User
        from ...services.job_match_service import extract_job_skills, normalize_user_skills
        job = await db.get(DwdJobPost, body.job_id)
        me = await db.get(_User, uid)
        if job and me:
            job_skills = extract_job_skills(job)
            if job_skills:
                have = {s.lower() for s in normalize_user_skills(me.skills if isinstance(me.skills, list) else [])}
                gap = [s for s in job_skills if s.lower() not in have]
                skill_line = f"\n【该岗位要求技能】{'、'.join(job_skills[:10])}"
                if gap:
                    skill_line += (
                        f"\n【候选人可能欠缺】{'、'.join(gap[:8])}"
                        "（请在合适轮次自然地考察这些技能的真实掌握程度，不要机械罗列）"
                    )
                job_ctx = f"{job_ctx}{skill_line}".strip()

    rag_hits = await search_knowledge(
        db,
        " ".join([position or "", profile_ctx or "", job_ctx or "", "面试 常见问题 岗位要求"]).strip(),
        top_k=4,
        source_types=["job", "article", "ods", "user_event"],
    )
    if rag_hits:
        rag_text = "\n".join(f"- {item.get('title')}: {(item.get('content') or '')[:220]}" for item in rag_hits)
        job_ctx = f"{job_ctx}\n\n【RAG 知识库命中】\n{rag_text}".strip()

    persona = cfg["personas"][0]
    first_q = await _gen_question(position, job_ctx, persona, [], cfg, mode="next", qtype="text")
    transcript = [{
        "role": "interviewer", "interviewer": persona["name"], "persona_key": persona["key"],
        "focus": persona["focus"], "content": first_q, "qtype": "text",
    }]

    s = InterviewSession(
        user_id=uid,
        target_position=position or "通用岗位",
        job_id=body.job_id,
        status="ongoing",
        panel=cfg,
        transcript=transcript,
        turn_index=0,
        total_turns=MAX_QUESTIONS,
    )
    db.add(s)
    await db.flush()
    await record_user_event(
        db, user_id=uid, event_type="interview_start",
        content=f"开始模拟面试（{MODE_LABELS.get(cfg['mode'])}）：{s.target_position}",
        source="interview", source_id=s.id,
        metadata={"target_position": s.target_position, "mode": cfg["mode"], "language": cfg["language"],
                  "rag_candidate": True, "rag_hit_count": len(rag_hits)},
        auto_process=True, commit=False,
    )
    await record_business_workflow_run(
        db, code="interview_coaching_workflow_v1", user_id=uid, trigger_mode="user_action",
        input_payload={
            "session_id": s.id,
            "target_position": s.target_position,
            "job_id": body.job_id,
            "mode": cfg["mode"],
            "language": cfg["language"],
            "profile_context": profile_ctx,
        },
        output_payload={"first_question": first_q, "rag_hits": rag_hits[:4]},
        admin_summary={"business_module": "interview", "rag_hit_count": len(rag_hits), "stage": "start", "mode": cfg["mode"]},
        commit=False,
    )
    await db.commit()
    await db.refresh(s)

    return ApiResponse(data={
        "session_id": s.id,
        "status": s.status,
        "question": first_q,
        "qtype": "text",
        "progress": _progress(transcript, persona, cfg, "text"),
    })


@router.post("/{session_id}/answer", response_model=ApiResponse)
async def answer_interview(
    session_id: int,
    body: AnswerBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交回答 → 即时点评 → 自适应决定追问/换维度/收尾。"""
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    if s.status == "finished":
        return ApiResponse(code=400, message="本场面试已结束")

    cfg = _read_cfg(s)
    if body.behavior:
        cfg["behavior"] = body.behavior
        s.panel = cfg  # 持久化最新行为数据

    transcript = list(s.transcript or [])
    last_iv = _last_interviewer(transcript)
    cur_question = last_iv.get("content", "") if last_iv else ""
    cur_qtype = last_iv.get("qtype", "text") if last_iv else "text"
    last_key = last_iv.get("persona_key") if last_iv else None
    cur_persona = _persona_by_key(cfg, last_key)

    job_ctx = await _job_context(db, s.job_id)
    position = s.target_position

    ev = await _evaluate_answer(position, job_ctx, cur_persona, cur_question, body.answer.strip(), cfg, qtype=cur_qtype)
    feedback = {
        "score": ev["score"], "comment": ev["comment"], "correction": ev["correction"],
        "off_topic": ev["off_topic"], "interviewer": cur_persona["name"],
    }
    transcript.append({"role": "candidate", "interviewer": "", "focus": "", "content": body.answer.strip(), "feedback": feedback})
    s.turn_index = (s.turn_index or 0) + 1
    asked = len(_interviewer_turns(transcript))

    finish = False
    if asked >= MAX_QUESTIONS:
        finish = True
    elif ev["decision"] == "wrap_up" and asked >= MIN_QUESTIONS:
        finish = True

    # 技术岗兜底：收尾前若还没考过代码题，先补一道
    force_code = False
    if finish and _is_technical(position) and not _code_already_asked(transcript) and asked < MAX_QUESTIONS:
        finish = False
        force_code = True

    if finish:
        report = await _gen_report(position, job_ctx, transcript, cfg, behavior=cfg.get("behavior"))
        s.transcript = transcript
        s.report = report
        s.overall_score = report.get("overall_score")
        s.status = "finished"
        await record_user_event(
            db, user_id=s.user_id, event_type="interview_report",
            content=f"模拟面试完成：{s.target_position}，得分 {s.overall_score}",
            source="interview", source_id=s.id,
            metadata={"target_position": s.target_position, "score": s.overall_score, "mode": cfg.get("mode"), "rag_candidate": True},
            auto_process=True, commit=False,
        )
        await record_business_workflow_run(
            db, code="interview_coaching_workflow_v1", user_id=s.user_id, trigger_mode="user_action",
            input_payload={"session_id": s.id, "target_position": s.target_position, "turns": len(transcript)},
            output_payload={"report": report},
            admin_summary={"business_module": "interview", "stage": "finished", "score": s.overall_score, "mode": cfg.get("mode")},
            commit=False,
        )
        await db.commit()
        return ApiResponse(data={"done": True, "feedback": feedback, "report": report,
                                 "progress": {"current": asked, "max": MAX_QUESTIONS, "adaptive": True}})

    # 生成下一题
    if force_code:
        persona = _persona_by_key(cfg, "tech")
        mode, hint, qtype = "next", "", "code"
    elif ev["decision"] == "follow_up":
        persona = cur_persona
        mode, hint, qtype = "follow_up", "", "text"
        if ev["off_topic"] or ev["correction"]:
            hint = "针对其回答中模糊或跑题之处要求其澄清、举具体例子"
    else:
        persona = _next_persona(cfg, last_key)
        mode, hint = "next", ""
        want_code = persona["key"] == "tech" and _is_technical(position) and not _code_already_asked(transcript)
        qtype = "code" if want_code else "text"

    next_q = await _gen_question(position, job_ctx, persona, transcript, cfg, mode=mode, hint=hint, qtype=qtype)
    transcript.append({
        "role": "interviewer", "interviewer": persona["name"], "persona_key": persona["key"],
        "focus": persona["focus"], "content": next_q, "qtype": qtype,
    })
    s.transcript = transcript
    await db.commit()

    return ApiResponse(data={
        "done": False, "feedback": feedback, "question": next_q, "qtype": qtype,
        "progress": _progress(transcript, persona, cfg, qtype),
    })


@router.post("/{session_id}/finish", response_model=ApiResponse)
async def finish_interview(
    session_id: int,
    body: FinishBody | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """主动结束面试并立即生成评估报告（用于候选人提前收尾）。"""
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    if s.status == "finished" and s.report:
        return ApiResponse(data={"done": True, "report": s.report})

    transcript = list(s.transcript or [])
    if not any(t.get("role") == "candidate" for t in transcript):
        return ApiResponse(code=400, message="还没有任何回答，无法生成报告")

    cfg = _read_cfg(s)
    behavior = (body.behavior if body else None) or cfg.get("behavior")
    job_ctx = await _job_context(db, s.job_id)
    report = await _gen_report(s.target_position, job_ctx, transcript, cfg, behavior=behavior)
    s.report = report
    s.overall_score = report.get("overall_score")
    s.status = "finished"
    await record_user_event(
        db, user_id=s.user_id, event_type="interview_report",
        content=f"模拟面试提前结束：{s.target_position}，得分 {s.overall_score}",
        source="interview", source_id=s.id,
        metadata={"target_position": s.target_position, "score": s.overall_score, "rag_candidate": True, "early": True},
        auto_process=True, commit=False,
    )
    await db.commit()
    return ApiResponse(data={"done": True, "report": report})


@router.post("/{session_id}/resume_material", response_model=ApiResponse)
async def interview_to_resume(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """把整场面试转化为可直接用于简历的素材（STAR 项目描述、技能与亮点）。"""
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    transcript = list(s.transcript or [])
    candidate_answers = [t.get("content", "") for t in transcript if t.get("role") == "candidate"]
    if not candidate_answers:
        return ApiResponse(code=400, message="本场面试还没有回答内容")

    cfg = _read_cfg(s)
    convo = _history_text(transcript, limit=200)
    prompt = (
        f"以下是一场针对「{s.target_position}」岗位的模拟面试对话。"
        "请基于候选人在面试中暴露的项目经历、技能与亮点，生成可直接粘贴到简历里的素材。"
        f"{_lang_directive(cfg)}\n\n"
        f"【面试全程】\n{convo}\n\n"
        "请输出 Markdown，包含三个部分：\n"
        "## 项目经历（用 STAR 法则，2-3 条，每条含背景/任务/行动/结果，结果尽量量化）\n"
        "## 技能关键词（一行，逗号分隔）\n"
        "## 简历亮点 Bullet（3-5 条，动词开头、含量化结果）\n"
        "只基于候选人真实回答提炼，不要编造不存在的经历；信息不足处用中性占位提示候选人补充。"
    )
    material = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.4, source="interview")
    return ApiResponse(data={"material": (material or "").strip()})


@router.get("/sessions", response_model=ApiResponse)
async def list_sessions(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的历史面试。"""
    uid = int(current_user["sub"])
    rows = (await db.execute(
        select(InterviewSession)
        .where(InterviewSession.user_id == uid)
        .order_by(InterviewSession.created_at.desc())
        .limit(30)
    )).scalars().all()
    return ApiResponse(data=[{
        "id": s.id,
        "target_position": s.target_position,
        "status": s.status,
        "overall_score": s.overall_score,
        "mode_label": MODE_LABELS.get(_read_cfg(s).get("mode"), "标准面试"),
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in rows])


@router.get("/{session_id}", response_model=ApiResponse)
async def get_session(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    return ApiResponse(data=_session_public(s))


async def _gen_report(position: str, job_ctx: str, transcript: list[dict], cfg: dict, *, behavior: dict | None = None) -> dict:
    """综合整场面试（含每轮即时点评、行为分析）生成多维度终评报告。"""
    convo = _history_text(transcript, limit=200)
    behavior_text = _behavior_text(behavior, cfg.get("language", "zh"))
    behavior_block = f"\n【摄像头行为分析】{behavior_text}\n" if behavior_text else ""
    prompt = (
        "你是面试评审委员会，请综合下面整场模拟面试的对话（含多位面试官的提问与候选人的回答）"
        f"对应聘「{position}」的候选人给出客观评估。{job_ctx}{behavior_block}\n"
        f"{_lang_directive(cfg)}\n\n"
        f"【面试全程】\n{convo}\n\n"
        "请只输出如下 JSON：\n"
        '{"overall_score": 0-100整数, "summary": "一段总体评价", '
        '"dimensions": [{"name":"专业能力","score":0-100,"comment":"简评"},'
        '{"name":"沟通表达","score":0-100,"comment":"简评"},'
        '{"name":"逻辑思维","score":0-100,"comment":"简评"},'
        '{"name":"岗位匹配","score":0-100,"comment":"简评"},'
        '{"name":"职业素养","score":0-100,"comment":"简评"}], '
        '"per_interviewer": [{"interviewer":"面试官名","score":0-100,"comment":"简评"}], '
        '"strengths": ["亮点1","亮点2"], "improvements": ["改进建议1","改进建议2","改进建议3"]}\n'
        + ("若有行为分析数据，请在 summary 或职业素养维度中结合表情/眼神等表现给出建议。" if behavior_text else "")
        + "评价要具体、对应候选人真实回答，不要泛泛而谈。只输出 JSON。"
    )
    raw = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.4, source="interview")
    parsed = _safe_parse_json(raw)
    if parsed is None:
        report = {
            "overall_score": None,
            "summary": (raw or "面试已结束，感谢参与。").strip()[:500],
            "dimensions": [], "per_interviewer": [], "strengths": [],
            "improvements": [s.strip("·-• ") for s in (raw or "").split("\n") if s.strip()][:6],
        }
    else:
        report = {
            "overall_score": _coerce_int(parsed.get("overall_score")),
            "summary": str(parsed.get("summary", ""))[:600],
            "dimensions": _dim_list(parsed.get("dimensions")),
            "per_interviewer": _dim_list(parsed.get("per_interviewer"), key="interviewer"),
            "strengths": _str_list(parsed.get("strengths")),
            "improvements": _str_list(parsed.get("improvements")),
        }
    if behavior_text:
        report["behavior"] = {**(behavior or {}), "summary": behavior_text}
    return report


def _safe_parse_json(text: str):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (json.JSONDecodeError, ValueError):
        return None


def _coerce_int(v):
    try:
        return max(0, min(100, int(float(v))))
    except (TypeError, ValueError):
        return None


def _str_list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()][:8]
    if isinstance(v, str) and v.strip():
        return [v.strip()]
    return []


def _dim_list(v, key: str = "name") -> list[dict]:
    out = []
    if isinstance(v, list):
        for item in v:
            if not isinstance(item, dict):
                continue
            out.append({
                key: str(item.get(key, "")).strip(),
                "score": _coerce_int(item.get("score")),
                "comment": str(item.get("comment", "")).strip()[:200],
            })
    return out[:8]
