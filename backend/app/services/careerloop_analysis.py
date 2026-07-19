"""Deterministic cross-product career analysis backed by the real DWD job table."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import DwdJobPost, User
from .job_match_service import analyze_skill_gap, recommend_jobs


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _number(value: Any) -> int | float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return 0
    if number > 100:
        return 100
    return round(number, 1)


def normalize_passport(raw: dict) -> dict[str, Any]:
    """Normalize the stable fields used by both website frontends.

    The bridge may add metadata around the CareerLoop agent profile. Keeping the
    normalizer tolerant lets the two services evolve independently without
    inventing missing values.
    """
    root = _dict(raw)
    passport = _dict(root.get("passport")) or root
    profile = (
        _dict(passport.get("profile"))
        or _dict(passport.get("agentProfile"))
        or passport
    )
    readiness = _dict(profile.get("readiness"))
    target = _dict(profile.get("target"))
    behavior = _dict(profile.get("behavior"))

    skill_entries: list[dict[str, Any]] = []
    for item in _list(profile.get("skills")):
        if isinstance(item, str):
            name = item.strip()
            if name:
                skill_entries.append({"name": name, "category": "", "level": None, "source": ""})
        elif isinstance(item, dict):
            name = str(item.get("name") or item.get("skill") or "").strip()
            if name:
                skill_entries.append({
                    "name": name,
                    "category": str(item.get("category") or ""),
                    "level": _number(item.get("level")),
                    "source": str(item.get("source") or ""),
                })

    dimension_keys = (
        ("direction", "方向清晰度", "directionClarityPercent"),
        ("resume", "简历可投递度", "resumeReadinessPercent"),
        ("interview", "面试准备度", "interviewReadinessPercent"),
        ("action", "行动连续性", "actionContinuityPercent"),
    )
    dimensions = [
        {"key": key, "label": label, "value": _number(readiness.get(field))}
        for key, label, field in dimension_keys
        if _number(readiness.get(field)) is not None
    ]

    display_name = (
        root.get("studentName")
        or root.get("displayName")
        or _dict(root.get("student")).get("name")
        or profile.get("displayName")
        or ""
    )
    education_raw = profile.get("education") or root.get("education")
    if isinstance(education_raw, dict):
        education: dict | str = {
            key: education_raw.get(key)
            for key in ("school", "major", "degree", "graduationYear")
            if education_raw.get(key) not in (None, "")
        }
    else:
        education = str(education_raw or "")
    updated_at = (
        profile.get("updatedAt")
        or profile.get("sourceUpdatedAt")
        or profile.get("generatedAt")
        or passport.get("updatedAt")
        or passport.get("sourceUpdatedAt")
        or passport.get("generatedAt")
        or root.get("updatedAt")
        or root.get("sourceUpdatedAt")
        or root.get("generatedAt")
    )
    return {
        "source": str(root.get("source") or passport.get("source") or "CareerLoop"),
        "displayName": str(display_name or ""),
        "education": education,
        "targetRole": str(target.get("role") or profile.get("targetRole") or ""),
        "targetSource": str(target.get("source") or ""),
        "targetConfidence": _number(target.get("confidence")),
        "currentStage": str(profile.get("currentStage") or ""),
        "personalizationLevel": str(profile.get("personalizationLevel") or ""),
        "completenessScore": _number(profile.get("completenessScore")),
        "readiness": {
            "overall": _number(
                readiness.get("overallPercent")
                if "overallPercent" in readiness
                else readiness.get("score")
            ),
            "dimensions": dimensions,
            "hasAssessment": readiness.get("hasAssessment"),
            "hasResume": readiness.get("hasResume"),
            "hasInterview": readiness.get("hasInterview"),
            "hasPlan": readiness.get("hasPlan"),
        },
        "skills": skill_entries,
        "behavior": behavior,
        "missingSignals": _list(profile.get("missingSignals")),
        "evidence": _dict(profile.get("evidence")),
        "openTasks": _list(profile.get("openTasks") or root.get("openTasks")),
        "recentInterventions": _list(
            profile.get("recentInterventions") or root.get("recentInterventions")
        ),
        "updatedAt": updated_at,
        "sourceUpdatedAt": (
            profile.get("sourceUpdatedAt")
            or passport.get("sourceUpdatedAt")
            or root.get("sourceUpdatedAt")
        ),
    }


def _analysis_user(website_user: User, passport: dict[str, Any]) -> SimpleNamespace:
    passport_skills = [
        str(item.get("name"))
        for item in passport.get("skills", [])
        if isinstance(item, dict) and item.get("name")
    ]
    website_skills = (
        [str(item) for item in website_user.skills]
        if isinstance(website_user.skills, list)
        else []
    )
    # CareerLoop 的技能有成长证据链，应作为跨端分析的首选；仅在护照尚无
    # 技能时退回网站自填画像，避免把旧缓存/自填值冒充为护照证据。
    skills = list(dict.fromkeys(passport_skills or website_skills))
    education = passport.get("education")
    passport_major = (
        str(education.get("major") or "")
        if isinstance(education, dict)
        else ""
    )
    return SimpleNamespace(
        id=website_user.id,
        major=passport_major or website_user.major or "",
        target_city=website_user.target_city or "",
        target_position=passport.get("targetRole") or website_user.target_position or "",
        current_stage=passport.get("currentStage") or website_user.current_stage or "",
        skills=skills,
    )


def suggested_intervention(gap_item: dict | None, analyzed_jobs: int) -> dict | None:
    if not gap_item or not gap_item.get("skill"):
        return None
    skill = str(gap_item["skill"])
    count = int(gap_item.get("count") or 0)
    return {
        "skill": skill,
        "title": f"完成一项「{skill}」能力补强任务",
        "description": (
            f"围绕目标岗位完成一次可验证的 {skill} 练习，并在 CareerLoop 留下成果证据。"
        ),
        "priority": "HIGH",
        "dueDate": (date.today() + timedelta(days=7)).isoformat(),
        "evidence": {
            "skill": skill,
            "demandCount": count,
            "analyzedJobs": analyzed_jobs,
            "marketCoverage": None,
        },
        "target": "/pages/agent/index",
    }


async def build_careerloop_analysis(
    db: AsyncSession,
    website_user: User,
    raw_passport: dict,
) -> dict[str, Any]:
    passport = normalize_passport(raw_passport)
    profile = _analysis_user(website_user, passport)
    total_jobs = int(
        (await db.execute(select(func.count(DwdJobPost.id)))).scalar_one() or 0
    )

    if total_jobs:
        gap = await analyze_skill_gap(db, profile, pool=300, top_n=12)
        top_jobs = await recommend_jobs(
            db,
            profile,
            limit=5,
            candidate_pool=200,
            use_cached_user_vector=False,
        )
        status = "ready"
    else:
        gap = {
            "analyzed_jobs": 0,
            "scoped_to_direction": False,
            "direction": profile.target_position or profile.major,
            "coverage": None,
            "top_demanded": [],
            "have": [],
            "gap": [],
        }
        top_jobs = []
        status = "no_job_data"

    intervention = suggested_intervention(
        gap.get("gap", [None])[0] if gap.get("gap") else None,
        int(gap.get("analyzed_jobs") or 0),
    )
    if intervention:
        intervention["evidence"]["marketCoverage"] = gap.get("coverage")
    return {
        "passport": passport,
        "market": {
            "status": status,
            "coverage": gap.get("coverage"),
            "totalJobs": total_jobs,
            "analyzedJobs": gap.get("analyzed_jobs", 0),
            "scopedToDirection": gap.get("scoped_to_direction", False),
            "direction": gap.get("direction") or "",
            "skillGaps": gap.get("gap") or [],
            "coveredSkills": gap.get("have") or [],
            "topDemandedSkills": gap.get("top_demanded") or [],
            "topMatches": top_jobs,
            "method": "真实 DWD 岗位样本技能词频与确定性画像匹配",
        },
        "suggestedIntervention": intervention,
        "provenance": {
            "passport": "CareerLoop 成长护照",
            "market": "网站 DWD 真实岗位库",
            "generated": False,
        },
    }
