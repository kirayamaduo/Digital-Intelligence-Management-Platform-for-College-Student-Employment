"""简历模块路由 — /api/v1/resume

面向登录用户的简历管理（多份）与「简历顾问」AI 优化。

简历采用**灵活结构化内容**（content JSON）：用户可自定义板块标题、字段标题与数量，
上传简历时由 AI 按原简历真实结构解析，不再强行套用固定模板。
"""

import html as _html
import io
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import Resume, DwdJobPost
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...services.knowledge_index_service import search_knowledge
from ...services.user_event_service import record_user_event
from ...services.workflow_service import record_business_workflow_run

router = APIRouter(prefix="/api/v1/resume", tags=["简历"])


# ---------------------------------------------------------------------------
# 灵活内容结构（content）
#   {
#     "basics": {"name": "", "headline": "", "contacts": [{"label","value"}]},
#     "sections": [
#       {"title": "", "layout": "timeline|text|tags",
#        "items": [{"fields": [{"label","value"}], "detail": ""}]}
#     ]
#   }
# ---------------------------------------------------------------------------


class ResumeBody(BaseModel):
    title: str = Field("我的简历", max_length=100)
    content: dict | None = None


class OptimizeBody(BaseModel):
    target_job_id: int | None = None
    target_position: str = Field("", max_length=100)


def _default_content() -> dict:
    """新建简历的起始结构：给出常见板块与字段，引导用户填写。"""
    return {
        "basics": {
            "name": "",
            "headline": "",
            "contacts": [
                {"label": "电话", "value": ""},
                {"label": "邮箱", "value": ""},
                {"label": "意向城市", "value": ""},
            ],
        },
        "sections": [
            {
                "title": "教育经历",
                "layout": "timeline",
                "items": [{"fields": [
                    {"label": "学校", "value": ""},
                    {"label": "专业", "value": ""},
                    {"label": "学历", "value": ""},
                    {"label": "时间", "value": ""},
                ], "detail": ""}],
            },
            {
                "title": "实习 / 工作经历",
                "layout": "timeline",
                "items": [{"fields": [
                    {"label": "公司", "value": ""},
                    {"label": "职位", "value": ""},
                    {"label": "时间", "value": ""},
                ], "detail": ""}],
            },
            {
                "title": "项目经历",
                "layout": "timeline",
                "items": [{"fields": [
                    {"label": "项目名称", "value": ""},
                    {"label": "担任角色", "value": ""},
                    {"label": "时间", "value": ""},
                ], "detail": ""}],
            },
            {"title": "专业技能", "layout": "tags", "items": [{"fields": [], "detail": ""}]},
            {"title": "自我评价", "layout": "text", "items": [{"fields": [], "detail": ""}]},
        ],
    }


def _legacy_to_content(r: Resume) -> dict:
    """把旧版固定字段的简历转换为灵活 content（用于历史数据兼容）。"""
    contacts = []
    if r.phone:
        contacts.append({"label": "电话", "value": r.phone})
    if r.email:
        contacts.append({"label": "邮箱", "value": r.email})
    if r.intended_city:
        contacts.append({"label": "意向城市", "value": r.intended_city})

    sections = []
    if r.education:
        sections.append({"title": "教育经历", "layout": "text", "items": [{"fields": [], "detail": r.education}]})
    if r.experience:
        sections.append({"title": "实习 / 工作经历", "layout": "text", "items": [{"fields": [], "detail": r.experience}]})
    if r.projects:
        sections.append({"title": "项目经历", "layout": "text", "items": [{"fields": [], "detail": r.projects}]})
    if r.skill_text:
        sections.append({"title": "专业技能", "layout": "tags", "items": [{"fields": [], "detail": r.skill_text}]})
    if r.self_evaluation:
        sections.append({"title": "自我评价", "layout": "text", "items": [{"fields": [], "detail": r.self_evaluation}]})

    return {
        "basics": {
            "name": r.real_name or "",
            "headline": r.intended_position or "",
            "contacts": contacts,
        },
        "sections": sections or _default_content()["sections"],
    }


def _normalize_content(content: dict | None) -> dict:
    """规整 content，保证关键键存在、类型正确，避免脏数据破坏前端/PDF。"""
    content = content if isinstance(content, dict) else {}
    basics = content.get("basics") if isinstance(content.get("basics"), dict) else {}
    contacts = []
    for c in (basics.get("contacts") or []):
        if isinstance(c, dict):
            contacts.append({"label": str(c.get("label", ""))[:40], "value": str(c.get("value", ""))[:200]})
    norm_basics = {
        "name": str(basics.get("name", ""))[:60],
        "headline": str(basics.get("headline", ""))[:120],
        "contacts": contacts,
    }

    sections = []
    for s in (content.get("sections") or []):
        if not isinstance(s, dict):
            continue
        layout = s.get("layout") if s.get("layout") in ("timeline", "text", "tags") else "timeline"
        items = []
        for it in (s.get("items") or []):
            if not isinstance(it, dict):
                continue
            fields = []
            for f in (it.get("fields") or []):
                if isinstance(f, dict):
                    fields.append({"label": str(f.get("label", ""))[:40], "value": str(f.get("value", ""))[:400]})
            items.append({"fields": fields, "detail": str(it.get("detail", ""))[:4000]})
        sections.append({"title": str(s.get("title", ""))[:60], "layout": layout, "items": items})

    return {"basics": norm_basics, "sections": sections}


def _content_to_text(content: dict) -> str:
    """把 content 展平为可读文本，供 AI 顾问 / 关键词匹配使用。"""
    lines: list[str] = []
    b = content.get("basics", {})
    if b.get("name"):
        lines.append(f"姓名：{b['name']}")
    if b.get("headline"):
        lines.append(f"求职意向：{b['headline']}")
    for c in b.get("contacts", []):
        if c.get("value"):
            lines.append(f"{c.get('label','')}：{c['value']}")
    for s in content.get("sections", []):
        lines.append(f"\n【{s.get('title','')}】")
        for it in s.get("items", []):
            fld = " | ".join(f"{f.get('label','')}:{f.get('value','')}" for f in it.get("fields", []) if f.get("value"))
            if fld:
                lines.append(fld)
            if it.get("detail"):
                lines.append(it["detail"])
    return "\n".join(lines).strip()


def _apply_derived(r: Resume, content: dict) -> None:
    """从 content 派生回旧字段，保持 AI 顾问/匹配等既有功能可用。"""
    b = content.get("basics", {})
    r.real_name = (b.get("name") or "")[:50]
    r.intended_position = (b.get("headline") or "")[:100]
    for c in b.get("contacts", []):
        label = (c.get("label") or "").lower()
        val = c.get("value") or ""
        if not val:
            continue
        if "电话" in label or "phone" in label or "手机" in label:
            r.phone = val[:30]
        elif "邮" in label or "mail" in label or "@" in val:
            r.email = val[:100]
        elif "城市" in label or "city" in label or "地" in label:
            r.intended_city = val[:50]

    def _sec_text(keys: list[str]) -> str:
        for s in content.get("sections", []):
            title = (s.get("title") or "")
            if any(k in title for k in keys):
                parts = []
                for it in s.get("items", []):
                    fld = " ".join(f"{f.get('label','')}{f.get('value','')}" for f in it.get("fields", []) if f.get("value"))
                    if fld:
                        parts.append(fld)
                    if it.get("detail"):
                        parts.append(it["detail"])
                return "\n".join(parts)
        return ""

    r.education = _sec_text(["教育", "学历", "education"])[:4000]
    r.experience = _sec_text(["工作", "实习", "经历", "experience", "work"])[:4000]
    r.projects = _sec_text(["项目", "project"])[:4000]
    r.skill_text = _sec_text(["技能", "skill"])[:2000]
    r.self_evaluation = _sec_text(["评价", "自我", "summary", "简介"])[:2000]


def _get_content(r: Resume) -> dict:
    if r.content:
        try:
            return _normalize_content(json.loads(r.content))
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
    return _legacy_to_content(r)


def _resume_summary(r: Resume) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "intended_position": r.intended_position,
        "ai_score": r.ai_score,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _resume_detail(r: Resume) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "content": _get_content(r),
        "ai_score": r.ai_score,
        "ai_feedback": r.ai_feedback,
        "ai_target_job": r.ai_target_job,
        "last_optimized_at": r.last_optimized_at.isoformat() if r.last_optimized_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


async def _get_owned(db: AsyncSession, resume_id: int, user_id: int) -> Resume | None:
    r = await db.get(Resume, resume_id)
    if not r or r.user_id != user_id:
        return None
    return r


@router.get("", response_model=ApiResponse)
async def list_resumes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的简历列表。"""
    uid = int(current_user["sub"])
    rows = (
        await db.execute(
            select(Resume).where(Resume.user_id == uid).order_by(Resume.updated_at.desc())
        )
    ).scalars().all()
    return ApiResponse(data=[_resume_summary(r) for r in rows])


@router.post("", response_model=ApiResponse)
async def create_resume(
    body: ResumeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """新建简历（带起始结构，引导用户填写）。"""
    uid = int(current_user["sub"])
    content = _normalize_content(body.content) if body.content else _default_content()
    r = Resume(user_id=uid, title=body.title or "我的简历", content=json.dumps(content, ensure_ascii=False))
    _apply_derived(r, content)
    db.add(r)
    await db.commit()
    await db.refresh(r)
    return ApiResponse(message="已创建", data=_resume_detail(r))


def _extract_text_from_upload(filename: str, raw: bytes) -> str:
    """从上传的简历文件中抽取纯文本（支持 pdf / docx / txt / md）。"""
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            return "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"PDF 解析失败：{exc}")
    if name.endswith(".docx"):
        try:
            from docx import Document
            doc = Document(io.BytesIO(raw))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" ".join(c.text for c in row.cells))
            return "\n".join(parts)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Word 文档解析失败：{exc}")
    if name.endswith((".txt", ".md", ".markdown")):
        for enc in ("utf-8", "gbk", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="ignore")
    raise ValueError("仅支持 PDF、Word(.docx)、txt、md 格式")


async def _structure_resume_text(text: str) -> dict | None:
    """用大模型把简历纯文本解析为**灵活结构化** content；失败返回 None。"""
    text = (text or "").strip()
    if not text:
        return None
    snippet = text[:8000]
    prompt = (
        "你是简历解析助手。请把下面的简历纯文本解析为 JSON，**严格按简历本身的真实结构**划分板块，"
        "板块名称、字段名称都使用简历原文中的说法，不要套用固定模板，也不要遗漏内容。\n"
        "输出格式：\n"
        '{"basics": {"name":"姓名","headline":"求职意向或一句话头衔",'
        '"contacts":[{"label":"电话","value":""},{"label":"邮箱","value":""}]},'
        '"sections":[{"title":"板块标题","layout":"timeline|text|tags",'
        '"items":[{"fields":[{"label":"字段名","value":"字段值"}],"detail":"该条目的描述文本"}]}]}\n'
        "layout 选择：含明确条目(公司/学校/项目等，带时间)用 timeline，并把关键信息拆进 fields；"
        "技能/语言/爱好这类并列短词用 tags（写进 detail，用顿号或换行分隔）；纯段落描述用 text（写进 detail）。\n"
        "只输出 JSON，不要多余文字。\n\n【简历文本】\n" + snippet
    )
    try:
        raw = await llm_service.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            source="resume",
        )
        parsed = _safe_parse_json(raw)
        if parsed and isinstance(parsed, dict) and parsed.get("sections"):
            return _normalize_content(parsed)
    except Exception:  # noqa: BLE001
        pass
    return None


@router.post("/import", response_model=ApiResponse)
async def import_resume(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """上传已有简历（PDF/Word/txt/md），按原结构解析为灵活简历并保存。"""
    uid = int(current_user["sub"])
    raw = await file.read()
    if not raw:
        return ApiResponse(code=400, message="文件为空")
    if len(raw) > 8 * 1024 * 1024:
        return ApiResponse(code=400, message="文件过大（上限 8MB）")

    try:
        text = _extract_text_from_upload(file.filename or "", raw)
    except ValueError as exc:
        return ApiResponse(code=400, message=str(exc))

    if not text.strip():
        return ApiResponse(code=400, message="未能从文件中提取到文本，请确认不是扫描件/图片简历")

    content = await _structure_resume_text(text)
    parsed_ok = content is not None
    if not parsed_ok:
        # 兜底：把原文放进一个板块，避免内容丢失
        content = {
            "basics": {"name": "", "headline": "", "contacts": []},
            "sections": [{"title": "简历原文（请手动整理）", "layout": "text",
                          "items": [{"fields": [], "detail": text[:8000]}]}],
        }

    base_title = (content.get("basics", {}).get("name") or
                  (file.filename or "导入的简历").rsplit(".", 1)[0])[:100] or "导入的简历"
    r = Resume(user_id=uid, title=base_title, content=json.dumps(content, ensure_ascii=False))
    _apply_derived(r, content)
    db.add(r)
    await db.commit()
    await db.refresh(r)
    return ApiResponse(
        message="解析成功" if parsed_ok else "已导入原文（自动结构化失败，请手动整理）",
        data=_resume_detail(r),
    )


@router.get("/{resume_id}", response_model=ApiResponse)
async def get_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """简历详情（仅本人）。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    return ApiResponse(data=_resume_detail(r))


@router.put("/{resume_id}", response_model=ApiResponse)
async def update_resume(
    resume_id: int,
    body: ResumeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """保存简历。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    r.title = (body.title or r.title)[:100]
    if body.content is not None:
        content = _normalize_content(body.content)
        r.content = json.dumps(content, ensure_ascii=False)
        _apply_derived(r, content)
    await db.commit()
    await db.refresh(r)
    return ApiResponse(message="已保存", data=_resume_detail(r))


@router.delete("/{resume_id}", response_model=ApiResponse)
async def delete_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除简历。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    await db.delete(r)
    await db.commit()
    return ApiResponse(message="已删除")


# ---------------------------------------------------------------------------
# PDF 导出（服务端，WeasyPrint）
# ---------------------------------------------------------------------------

def _render_resume_html(content: dict, template: str = "classic") -> str:
    e = _html.escape

    def nl2br(s: str) -> str:
        return e(s).replace("\n", "<br/>")

    b = content.get("basics", {})
    contacts = " · ".join(
        f"{e(c.get('label',''))}：{e(c.get('value',''))}" if c.get("label") else e(c.get("value", ""))
        for c in b.get("contacts", []) if c.get("value")
    )

    sec_html = []
    for s in content.get("sections", []):
        items_html = []
        layout = s.get("layout", "timeline")
        for it in s.get("items", []):
            fields = [f for f in it.get("fields", []) if f.get("value")]
            detail = it.get("detail", "")
            if layout == "tags" or (not fields and layout != "timeline"):
                if detail:
                    parts = re.split(r"[,，、\n;；]+", detail)
                    tags = "".join(f'<span class="tag">{e(p.strip())}</span>' for p in parts if p.strip())
                    items_html.append(f'<div class="tags">{tags}</div>' if tags else "")
                continue
            head = ""
            if fields:
                primary = e(fields[0].get("value", ""))
                rest = "  ·  ".join(e(f.get("value", "")) for f in fields[1:])
                head = (f'<div class="item-head"><span class="item-primary">{primary}</span>'
                        f'<span class="item-rest">{rest}</span></div>')
            body = f'<div class="item-detail">{nl2br(detail)}</div>' if detail else ""
            if head or body:
                items_html.append(f'<div class="item">{head}{body}</div>')
        body_html = "".join(h for h in items_html if h)
        if not body_html and not s.get("title"):
            continue
        sec_html.append(
            f'<section class="sec"><h2 class="sec-title">{e(s.get("title",""))}</h2>'
            f'<div class="sec-body">{body_html}</div></section>'
        )

    css = """
    @page { size: A4; margin: 16mm 0; }
    * { box-sizing: border-box; }
    body { font-family: "Noto Sans CJK SC","Noto Sans CJK","WenQuanYi Zen Hei","Microsoft YaHei",sans-serif;
           color:#222; font-size:11pt; line-height:1.7; margin:0; }
    .sheet { padding: 0 18mm; }
    .name { font-size: 22pt; font-weight: 700; margin: 0 0 4px; }
    .headline { font-size: 12pt; color:#444; margin-bottom: 6px; }
    .contacts { font-size: 9.5pt; color:#555; }
    .head { border-bottom: 2px solid #333; padding-bottom: 10px; margin-bottom: 14px; }
    .sec { margin-bottom: 14px; page-break-inside: avoid; }
    .sec-title { font-size: 12.5pt; font-weight:700; margin:0 0 8px; }
    .item { margin-bottom: 9px; }
    .item-head { display:flex; justify-content:space-between; gap:12px; }
    .item-primary { font-weight:600; }
    .item-rest { color:#666; font-size:10pt; white-space:nowrap; }
    .item-detail { color:#333; font-size:10.5pt; margin-top:2px; }
    .tags { line-height: 2; }
    .tag { display:inline-block; border:1px solid #bbb; border-radius:3px; padding:1px 8px; margin:0 6px 6px 0; font-size:10pt; }
    """
    if template == "classic":
        css += """
        .name { color:#C23B22; }
        .sec-title { border-left:4px solid #C23B22; padding-left:10px; }
        """
    else:  # minimal
        css += """
        .head { text-align:center; }
        .contacts { text-align:center; }
        .sec-title { border-bottom:2px solid #222; padding-bottom:4px; letter-spacing:0.06em; }
        """

    return f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><style>{css}</style></head>
    <body><div class="sheet">
      <div class="head">
        <div class="name">{e(b.get('name','') or '姓名')}</div>
        {f'<div class="headline">{e(b.get("headline",""))}</div>' if b.get('headline') else ''}
        {f'<div class="contacts">{contacts}</div>' if contacts else ''}
      </div>
      {''.join(sec_html)}
    </div></body></html>"""


@router.get("/{resume_id}/pdf")
async def export_resume_pdf(
    resume_id: int,
    template: str = "classic",
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """服务端生成并下载格式化 PDF（WeasyPrint）。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")

    content = _get_content(r)
    tpl = template if template in ("classic", "minimal") else "classic"
    html_str = _render_resume_html(content, tpl)

    try:
        from weasyprint import HTML
    except Exception as exc:  # noqa: BLE001
        return ApiResponse(code=503, message=f"PDF 服务未就绪：{exc}")

    try:
        pdf_bytes = HTML(string=html_str).write_pdf()
    except Exception as exc:  # noqa: BLE001
        return ApiResponse(code=500, message=f"PDF 生成失败：{exc}")

    name = (content.get("basics", {}).get("name") or r.title or "resume").strip()
    headline = (content.get("basics", {}).get("headline") or "").strip()
    fname = (f"{name}_{headline}" if headline else name) or "resume"
    safe = re.sub(r'[\\/:*?"<>|\r\n]+', "_", fname)[:60]
    from urllib.parse import quote
    disposition = f"attachment; filename=resume.pdf; filename*=UTF-8''{quote(safe + '.pdf')}"
    return Response(content=pdf_bytes, media_type="application/pdf", headers={"Content-Disposition": disposition})


# ---------------------------------------------------------------------------
# 简历顾问 / 匹配
# ---------------------------------------------------------------------------

@router.post("/{resume_id}/optimize", response_model=ApiResponse)
async def optimize_resume(
    resume_id: int,
    body: OptimizeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """简历顾问：结合目标岗位，给出匹配评分与可执行优化建议。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")

    content = _get_content(r)
    resume_text = _content_to_text(content)

    job_ctx = ""
    target_label = body.target_position or content.get("basics", {}).get("headline") or "目标岗位"
    if body.target_job_id:
        job = await db.get(DwdJobPost, body.target_job_id)
        if job:
            target_label = f"{job.title} @ {job.company}"
            salary = ""
            if job.salary_min or job.salary_max:
                salary = f"{job.salary_min or ''}-{job.salary_max or ''}K"
            job_ctx = (
                f"目标岗位：{job.title}\n公司：{job.company}\n城市：{job.city}\n"
                f"学历要求：{job.education}\n经验要求：{job.experience}\n"
                f"薪资：{salary}\n岗位描述/要求：{job.description or '（无）'}"
            )
            # 注入岗位要求技能与「简历里尚未体现的技能」，让建议直击关键词缺口
            try:
                from ...services.job_match_service import extract_job_skills
                job_skills = extract_job_skills(job)
                if job_skills:
                    resume_lower = resume_text.lower()
                    missing_in_resume = [s for s in job_skills if s.lower() not in resume_lower]
                    job_ctx += f"\n岗位要求技能：{'、'.join(job_skills[:12])}"
                    if missing_in_resume:
                        job_ctx += (
                            f"\n简历中尚未体现的岗位技能：{'、'.join(missing_in_resume[:10])}"
                            "（若候选人确实具备，建议在技能/项目中补充这些关键词以通过 ATS 与初筛）"
                        )
            except Exception:  # noqa: BLE001
                pass
    if not job_ctx and body.target_position:
        job_ctx = f"目标岗位方向：{body.target_position}"

    rag_query = " ".join([target_label, r.intended_city or "", r.skill_text or "", r.projects or ""]).strip()
    rag_hits = await search_knowledge(db, rag_query or target_label, top_k=4, source_types=["job", "article", "ods", "user_event"])
    rag_context = "\n".join(
        f"- {item.get('title') or '知识片段'}：{(item.get('content') or item.get('text') or '')[:260]}"
        for item in rag_hits
    )

    prompt = (
        "你是资深简历优化顾问。请根据以下【简历】与【目标岗位】，输出 JSON：\n"
        '{"score": 0-100 的整数(简历与目标岗位的匹配度), '
        '"summary": "一句话总体评价", '
        '"strengths": ["亮点1","亮点2"], '
        '"gaps": ["与岗位的差距1","差距2"], '
        '"suggestions": ["可执行的改写/补充建议1","建议2","建议3"]}\n'
        "建议要具体、可操作（例如如何用 STAR 量化项目、补哪些关键词、突出哪些技能）。"
        "只输出 JSON，不要多余文字。\n\n"
        f"【简历】\n{resume_text}\n\n"
        f"【目标岗位】\n{job_ctx or '未指定具体岗位，请按通用求职标准评估。'}\n\n"
        f"【RAG 知识库命中】\n{rag_context or '暂无命中，请基于简历与岗位上下文谨慎分析。'}"
    )

    raw = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        source="resume",
    )

    parsed = _safe_parse_json(raw)
    if parsed is None:
        result = {
            "score": None,
            "summary": "简历顾问已给出建议",
            "strengths": [],
            "gaps": [],
            "suggestions": [s.strip("·-• ") for s in raw.split("\n") if s.strip()][:8],
        }
    else:
        result = {
            "score": _coerce_int(parsed.get("score")),
            "summary": str(parsed.get("summary", ""))[:300],
            "strengths": _str_list(parsed.get("strengths")),
            "gaps": _str_list(parsed.get("gaps")),
            "suggestions": _str_list(parsed.get("suggestions")),
        }

    r.ai_score = result["score"]
    r.ai_feedback = json.dumps(result, ensure_ascii=False)
    r.ai_target_job = target_label[:200]
    r.last_optimized_at = datetime.now(timezone.utc)
    await record_user_event(
        db,
        user_id=int(current_user["sub"]),
        event_type="resume_upload",
        content=f"简历优化：{target_label}\n{resume_text}",
        source="resume",
        source_id=r.id,
        metadata={
            "target": target_label,
            "score": result["score"],
            "rag_candidate": True,
            "rag_hit_count": len(rag_hits),
        },
        auto_process=True,
        commit=False,
    )
    await record_business_workflow_run(
        db,
        code="resume_optimization_workflow_v1",
        user_id=int(current_user["sub"]),
        trigger_mode="user_action",
        input_payload={"resume_id": r.id, "target": target_label, "target_job_id": body.target_job_id},
        output_payload={"result": result, "rag_hits": rag_hits[:4]},
        admin_summary={"business_module": "resume", "rag_hit_count": len(rag_hits), "score": result["score"]},
        commit=False,
    )
    await db.commit()

    return ApiResponse(data={"target": target_label, **result})


class MatchBody(BaseModel):
    resume_id: int
    job_id: int


_MATCH_STOPWORDS = {
    "岗位", "职位", "工作", "公司", "负责", "相关", "经验", "能力", "要求", "优先",
    "熟悉", "熟练", "掌握", "了解", "具备", "良好", "以上", "以及", "能够", "我们",
    "团队", "项目", "进行", "完成", "以及", "或者", "并且", "具有", "等等",
}


def _kw_set(text: str, topn: int = 30) -> set[str]:
    """从文本提取关键词集合（jieba 名词性词 + 长度过滤）。"""
    try:
        import jieba
        toks = jieba.lcut(text or "")
    except Exception:
        toks = (text or "").split()
    out = []
    for t in toks:
        t = t.strip().lower()
        if len(t) >= 2 and t not in _MATCH_STOPWORDS and not t.isdigit():
            out.append(t)
    return set(out[:topn] if topn else out)


@router.post("/match", response_model=ApiResponse)
async def match_resume_job(
    body: MatchBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """岗位适配度评分（即时、确定性，不依赖大模型）。"""
    r = await _get_owned(db, body.resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    job = await db.get(DwdJobPost, body.job_id)
    if not job:
        return ApiResponse(code=404, message="岗位不存在")

    content = _get_content(r)
    basics = content.get("basics", {})
    intended_position = basics.get("headline", "")
    intended_city = ""
    for c in basics.get("contacts", []):
        if "城市" in (c.get("label") or "") and c.get("value"):
            intended_city = c["value"]

    job_text = " ".join([job.title or "", job.category or "", job.description or ""])
    job_kw = _kw_set(job_text, topn=30)
    resume_text = _content_to_text(content).lower()

    matched = sorted([k for k in job_kw if k in resume_text])
    missing = sorted([k for k in job_kw if k not in resume_text])
    kw_ratio = (len(matched) / len(job_kw)) if job_kw else 0.0
    kw_score = round(kw_ratio * 60)

    pos_kw = _kw_set(intended_position, topn=10)
    title_kw = _kw_set(job.title or "", topn=10)
    pos_overlap = (len(pos_kw & title_kw) / len(title_kw)) if title_kw else 0.0
    pos_score = round(pos_overlap * 20)

    city_score = 20 if (intended_city and job.city and intended_city.strip() == job.city.strip()) else (10 if not intended_city else 0)

    total = min(100, kw_score + pos_score + city_score)

    return ApiResponse(data={
        "score": total,
        "dimensions": [
            {"name": "技能/关键词匹配", "score": kw_score, "full": 60,
             "comment": f"岗位关键词命中 {len(matched)}/{len(job_kw)}"},
            {"name": "意向岗位契合", "score": pos_score, "full": 20,
             "comment": f"与「{job.title}」方向匹配度"},
            {"name": "城市匹配", "score": city_score, "full": 20,
             "comment": (f"意向 {intended_city} / 岗位 {job.city}") if intended_city else "未填写意向城市"},
        ],
        "matched": matched[:20],
        "missing": missing[:20],
        "job_title": job.title,
        "resume_title": r.title,
    })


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
