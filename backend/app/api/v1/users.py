"""User management routes — /api/v1/users (admin only)"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import bump_auth_revision, get_current_user, require_admin
from ...db.database import get_db
from ...models.models import SystemSetting, User, UserEvent, UserRole, UserStatus
from ...schemas.schemas import ApiResponse, UserUpdate
from ...services.user_event_service import process_user_events

router = APIRouter(prefix="/api/v1/users", tags=["用户管理"])


class StatusUpdate(BaseModel):
    """状态更新请求体"""
    status: str  # active / disabled / banned


def _persona_key(user_id: int) -> str:
    return f"persona_matrix:user:{user_id}"


def _top_items(items: list, key: str = "score", limit: int = 8) -> list:
    clean = [item for item in items if isinstance(item, dict)]
    return sorted(clean, key=lambda item: float(item.get(key) or 0), reverse=True)[:limit]


def _summarize_persona(setting: SystemSetting | None, user: User) -> dict:
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    profile = final_persona.get("profile") if isinstance(final_persona.get("profile"), dict) else {}
    meta = final_persona.get("meta") if isinstance(final_persona.get("meta"), dict) else {}
    matrix = final_persona.get("matrix") if isinstance(final_persona.get("matrix"), dict) else {}
    tags = value.get("tags") if isinstance(value.get("tags"), dict) else {}
    hard_skills = _top_items(profile.get("hard_skills") or [], limit=12)
    soft_skills = _top_items(profile.get("soft_skills") or [], limit=8)
    career_intent = dict(profile.get("career_intent")) if isinstance(profile.get("career_intent"), dict) else {}
    intent_matrix = matrix.get("intent_matrix") if isinstance(matrix.get("intent_matrix"), dict) else {}

    fallback_intents = {
        "target_position": user.target_position,
        "target_city": user.target_city,
        "current_stage": user.current_stage,
        "major": user.major,
    }
    for key, fallback in fallback_intents.items():
        if fallback and not career_intent.get(key):
            career_intent[key] = fallback

    fallback_skills = user.skills if isinstance(user.skills, list) else []
    if fallback_skills and not hard_skills:
        hard_skills = [
            {"name": str(skill), "score": 50, "confidence": 0.5, "source": "profile"}
            for skill in fallback_skills[:12]
        ]

    tag_items = [
        {"key": key, **tag}
        for key, tag in tags.items()
        if isinstance(tag, dict)
    ]
    if not tag_items:
        for key, fallback_value in fallback_intents.items():
            if fallback_value:
                tag_items.append({
                    "key": f"profile.{key}",
                    "value": fallback_value,
                    "score": 50,
                    "source": "profile",
                })
        for skill in fallback_skills[:12]:
            tag_items.append({
                "key": f"profile.skill.{skill}",
                "value": str(skill),
                "score": 50,
                "source": "profile",
            })

    display_tag_count = meta.get("tag_count") or len(tags) or len(tag_items)
    display_confidence = meta.get("average_confidence") or (50 if tag_items else 0)

    return {
        "has_generated": bool(final_persona),
        "updated_at": value.get("updated_at") or final_persona.get("generated_at"),
        "tag_count": display_tag_count,
        "average_confidence": display_confidence,
        "source_summary": meta.get("source_summary") or [],
        "career_intent": career_intent,
        "intent_matrix": intent_matrix,
        "hard_skills": hard_skills,
        "soft_skills": soft_skills,
        "top_tags": _top_items(tag_items, limit=16),
        "final_persona": final_persona,
    }


# ---------- 动态特质（每人维度数/内容可变）----------

_TRAIT_CATEGORY_META: dict[str, tuple[str, str]] = {
    "manual": ("我的标签", "#C23B22"),
    "skill": ("硬技能", "#C23B22"),
    "intent": ("职业意向", "#3F51B5"),
    "soft_skill": ("软技能", "#7B8D6E"),
    "interest": ("兴趣信号", "#B8975A"),
    "profile": ("基础画像", "#5A7B9A"),
    "preference": ("潜在偏好", "#8B7355"),
    "goal": ("近期目标", "#6B8E5A"),
    "other": ("其他特质", "#888888"),
}

_INTENT_FIELD_LABELS: dict[str, str] = {
    "target_position": "目标岗位",
    "target_city": "意向城市",
    "current_stage": "当前阶段",
    "major": "专业方向",
    "preferred_cities": "偏好城市",
    "salary_expectation_lower": "期望薪资下限",
    "salary_expectation_upper": "期望薪资上限",
    "work_mode": "工作方式",
    "job_search_stage": "求职状态",
}


def _trait_key_category(key: str) -> tuple[str, str]:
    """从画像 tag key 解析类别与展示标签。"""
    if key.startswith("skill."):
        return "skill", key.split(".", 1)[1]
    if key.startswith("intent."):
        field = key.split(".", 1)[1]
        return "intent", _INTENT_FIELD_LABELS.get(field, field)
    if key.startswith("soft_skill."):
        return "soft_skill", key.split(".", 1)[1]
    if key.startswith("profile.skill."):
        return "skill", key.split(".", 2)[2]
    if key.startswith("profile."):
        field = key.split(".", 1)[1]
        return "profile", _INTENT_FIELD_LABELS.get(field, field)
    if key.startswith("latent_preferences."):
        return "preference", key.split(".", 1)[1]
    if key.startswith("recent_goals."):
        return "goal", key.split(".", 1)[1]
    return "interest", key


def _trait_size_tier(score: float, max_score: float) -> str:
    ratio = score / max(max_score, 1.0)
    if ratio >= 0.75:
        return "lg"
    if ratio >= 0.45:
        return "md"
    return "sm"


def _manual_tags_key(user_id: int) -> str:
    return f"persona_manual:user:{user_id}"


async def load_manual_tags(db: AsyncSession, user_id: int) -> list[str]:
    row = await db.get(SystemSetting, _manual_tags_key(user_id))
    if not row or not isinstance(row.value, dict):
        return []
    tags = row.value.get("tags")
    if not isinstance(tags, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        text = str(raw).strip()[:30]
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= 30:
            break
    return out


async def load_manual_tags_bulk(db: AsyncSession, user_ids: list[int]) -> dict[int, list[str]]:
    """批量加载多位用户的自贴标签（一次查询，避免撮合场景 N+1）。"""
    if not user_ids:
        return {}
    keys = {_manual_tags_key(uid): uid for uid in set(user_ids)}
    rows = (
        await db.execute(select(SystemSetting).where(SystemSetting.key.in_(list(keys.keys()))))
    ).scalars().all()
    out: dict[int, list[str]] = {}
    for row in rows:
        uid = keys.get(row.key)
        if uid is None or not isinstance(row.value, dict):
            continue
        tags = row.value.get("tags")
        if not isinstance(tags, list):
            continue
        clean: list[str] = []
        seen: set[str] = set()
        for raw in tags:
            text = str(raw).strip()[:30]
            key = text.lower()
            if not text or key in seen:
                continue
            seen.add(key)
            clean.append(text)
            if len(clean) >= 30:
                break
        out[uid] = clean
    return out


async def save_manual_tags(db: AsyncSession, user_id: int, tags: list[str]) -> list[str]:
    from datetime import datetime, timezone

    clean: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        text = str(raw).strip()[:30]
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        clean.append(text)
        if len(clean) >= 30:
            break

    key = _manual_tags_key(user_id)
    row = await db.get(SystemSetting, key)
    value = {"tags": clean, "updated_at": datetime.now(timezone.utc).isoformat()}
    if row:
        row.value = value
    else:
        db.add(SystemSetting(key=key, value=value))
    await db.commit()
    return clean


def _build_portrait_summary(user: User, manual_tags: list[str], system_traits: list[dict]) -> str:
    parts: list[str] = []
    if user.target_position:
        parts.append(f"目标岗位 {user.target_position}")
    if user.target_city:
        parts.append(f"意向城市 {user.target_city}")
    if user.current_stage:
        parts.append(user.current_stage)
    if manual_tags:
        preview = "、".join(manual_tags[:4])
        suffix = f" 等{len(manual_tags)}个" if len(manual_tags) > 4 else ""
        parts.append(f"自贴标签 {preview}{suffix}")
    if system_traits:
        parts.append(f"系统另识别 {len(system_traits)} 项特质")
    if not parts:
        return "给自己贴几个标签，或补充基本资料；继续使用平台，画像会从你的行为中自动生长。"
    return " · ".join(parts) + "。这些内容用于岗位推荐、问数过滤、好友撮合与数字员工上下文。"


def build_dynamic_traits(
    setting: SystemSetting | None,
    user: User,
    summary: dict,
    manual_tags: list[str] | None = None,
) -> dict:
    """将画像矩阵折叠为「动态特质集合」——每人特质数量与类别均可不同。"""
    traits: list[dict] = []
    seen: set[str] = set()

    def add(
        category: str,
        label: str,
        value: str,
        score: float,
        source: str,
        trait_id: str = "",
    ) -> None:
        text = str(value or "").strip()
        if not text:
            return
        dedupe = f"{category}:{text.lower()}"
        if dedupe in seen:
            return
        seen.add(dedupe)
        score_f = float(score) if isinstance(score, (int, float)) else 50.0
        score_f = round(min(max(score_f, 0), 100), 1)
        meta = _TRAIT_CATEGORY_META.get(category, _TRAIT_CATEGORY_META["other"])
        traits.append({
            "id": trait_id or dedupe,
            "category": category,
            "category_label": meta[0],
            "category_color": meta[1],
            "label": label or text,
            "value": text,
            "score": score_f,
            "confidence": round(score_f / 100.0, 2),
            "source": source or "unknown",
            "editable": category == "manual" and source == "user",
        })

    for tag in manual_tags or []:
        add("manual", "我的标签", tag, 90, "user", f"manual.{tag}")

    raw_tags: dict = {}
    if setting and isinstance(setting.value, dict):
        raw = setting.value.get("tags")
        if isinstance(raw, dict):
            raw_tags = raw

    for key, tag in raw_tags.items():
        if not isinstance(tag, dict):
            continue
        cat, lbl = _trait_key_category(str(key))
        add(cat, lbl, tag.get("value", ""), tag.get("score", 50), tag.get("source", ""), str(key))

    final = summary.get("final_persona") if isinstance(summary.get("final_persona"), dict) else {}
    profile = final.get("profile") if isinstance(final.get("profile"), dict) else {}
    matrix = final.get("matrix") if isinstance(final.get("matrix"), dict) else {}
    intent_matrix = matrix.get("intent_matrix") if isinstance(matrix.get("intent_matrix"), dict) else {}

    for item in profile.get("hard_skills") or []:
        if isinstance(item, dict) and item.get("name"):
            add("skill", item["name"], item["name"], item.get("score", 50), item.get("source", ""), f"skill.{item['name']}")

    for item in profile.get("soft_skills") or []:
        if isinstance(item, dict) and item.get("name"):
            add("soft_skill", item["name"], item["name"], item.get("score", 50), item.get("source", ""), f"soft_skill.{item['name']}")

    for item in profile.get("skill_interests") or []:
        if not isinstance(item, dict):
            continue
        tag_key = str(item.get("tag") or "")
        cat, lbl = _trait_key_category(tag_key) if tag_key else ("interest", str(item.get("value", "")))
        add(cat, lbl, item.get("value", ""), item.get("score", 40), item.get("source", ""), tag_key or "")

    career_intent = profile.get("career_intent") if isinstance(profile.get("career_intent"), dict) else {}
    for field, val in career_intent.items():
        if field == "confidence" or val in ("", None, [], {}):
            continue
        im = intent_matrix.get(field) if isinstance(intent_matrix.get(field), dict) else {}
        display = ", ".join(val) if isinstance(val, list) else str(val)
        add(
            "intent",
            _INTENT_FIELD_LABELS.get(field, field),
            display,
            im.get("score", 50),
            im.get("source") or "profile",
            f"intent.{field}",
        )

    if not traits:
        for field, val in {
            "target_position": user.target_position,
            "target_city": user.target_city,
            "current_stage": user.current_stage,
            "major": user.major,
        }.items():
            if val:
                add("profile", _INTENT_FIELD_LABELS.get(field, field), str(val), 50, "profile", f"profile.{field}")
        for sk in (user.skills if isinstance(user.skills, list) else [])[:12]:
            add("skill", str(sk), str(sk), 50, "profile", f"profile.skill.{sk}")

    traits.sort(key=lambda t: t["score"], reverse=True)
    max_score = max((t["score"] for t in traits), default=100.0)
    for t in traits:
        t["size"] = _trait_size_tier(t["score"], max_score)

    groups_map: dict[str, list] = {}
    for t in traits:
        groups_map.setdefault(t["category"], []).append(t)

    trait_groups = []
    for cat, items in groups_map.items():
        meta = _TRAIT_CATEGORY_META.get(cat, _TRAIT_CATEGORY_META["other"])
        trait_groups.append({
            "key": cat,
            "label": meta[0],
            "color": meta[1],
            "count": len(items),
            "traits": sorted(items, key=lambda x: x["score"], reverse=True),
        })
    trait_groups.sort(key=lambda g: (g["count"], g["traits"][0]["score"] if g["traits"] else 0), reverse=True)

    skill_traits = [t for t in traits if t["category"] == "skill"]
    manual_trait_list = [t for t in traits if t["category"] == "manual"]
    system_traits = [t for t in traits if t["category"] != "manual"]

    manual_lower = {t["value"].lower() for t in manual_trait_list}
    suggested_tags: list[str] = []
    for t in system_traits:
        val = str(t.get("value") or "").strip()
        if val and val.lower() not in manual_lower and val not in suggested_tags:
            suggested_tags.append(val)
        if len(suggested_tags) >= 8:
            break

    return {
        "traits": traits,
        "manual_tags": [t["value"] for t in manual_trait_list],
        "manual_traits": manual_trait_list,
        "system_traits": system_traits,
        "suggested_tags": suggested_tags,
        "portrait_summary": _build_portrait_summary(user, [t["value"] for t in manual_trait_list], system_traits),
        "trait_count": len(traits),
        "category_count": len(trait_groups),
        "trait_groups": trait_groups,
    }


async def _recent_persona_events(db: AsyncSession, user_id: int, limit: int = 12) -> list[dict]:
    rows = (
        await db.execute(
            select(UserEvent)
            .where(UserEvent.user_id == user_id)
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": event.id,
            "event_type": event.event_type,
            "source": event.source,
            "source_id": event.source_id,
            "processed": event.processed,
            "content": (event.content or "")[:180],
            "metadata": event.metadata_json or {},
            "created_at": event.created_at,
        }
        for event in rows
    ]


async def _persona_event_counts(db: AsyncSession, user_id: int) -> dict:
    total = await db.scalar(select(func.count(UserEvent.id)).where(UserEvent.user_id == user_id)) or 0
    pending = await db.scalar(
        select(func.count(UserEvent.id)).where(
            UserEvent.user_id == user_id,
            UserEvent.processed == False,  # noqa: E712
        )
    ) or 0
    processed = await db.scalar(
        select(func.count(UserEvent.id)).where(
            UserEvent.user_id == user_id,
            UserEvent.processed == True,  # noqa: E712
        )
    ) or 0
    return {"total": total, "pending": pending, "processed": processed}


def _user_to_dict(user: User, persona: dict | None = None) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "nickname": user.nickname,
        "role": user.role.value,
        "status": user.status.value,
        "is_verified": user.is_verified,
        "major": user.major,
        "target_position": user.target_position,
        "target_city": user.target_city,
        "current_stage": user.current_stage,
        "skills": user.skills or [],
        "persona": persona or {},
        "created_at": user.created_at,
        "last_login_at": user.last_login_at,
    }


@router.get("", response_model=ApiResponse)
async def list_users(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    keyword: str = Query(None, description="搜索关键词"),
    role: str = Query(None, description="按角色筛选"),
    status_filter: str = Query(None, alias="status", description="按状态筛选"),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """分页获取用户列表"""
    query = select(User)

    if keyword:
        query = query.where(
            User.username.like(f"%{keyword}%")
            | User.email.like(f"%{keyword}%")
            | User.nickname.like(f"%{keyword}%")
        )
    if role:
        query = query.where(User.role == role)
    if status_filter:
        query = query.where(User.status == status_filter)

    # 总数
    count_q = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_q)
    total = total_result.scalar()

    # 分页（按创建时间倒序，同一时间戳用 id 兜底，避免种子数据同时间戳导致的乱序）
    offset = (page - 1) * page_size
    query = query.order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(page_size)
    result = await db.execute(query)
    users = result.scalars().all()
    user_ids = [user.id for user in users]
    persona_rows = (
        await db.execute(select(SystemSetting).where(SystemSetting.key.in_([_persona_key(uid) for uid in user_ids])))
        if user_ids else None
    )
    persona_by_key = {row.key: row for row in persona_rows.scalars().all()} if persona_rows else {}

    return ApiResponse(data={
        "total": total,
        "items": [
            _user_to_dict(user, _summarize_persona(persona_by_key.get(_persona_key(user.id)), user))
            for user in users
        ],
    })


@router.get("/{user_id}", response_model=ApiResponse)
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取单个用户详情"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    setting = await db.get(SystemSetting, _persona_key(user.id))
    data = _user_to_dict(user, _summarize_persona(setting, user))
    data["persona_events"] = await _recent_persona_events(db, user.id)
    data["persona_event_counts"] = await _persona_event_counts(db, user.id)
    return ApiResponse(data=data)


@router.post("/{user_id}/persona/process", response_model=ApiResponse)
async def process_user_persona(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Immediately process pending persona events for one user."""
    user = await db.get(User, user_id)
    if not user:
        return ApiResponse(code=404, message="用户不存在")
    result = await process_user_events(db, user_id=user_id)
    setting = await db.get(SystemSetting, _persona_key(user_id))
    data = _user_to_dict(user, _summarize_persona(setting, user))
    data["persona_events"] = await _recent_persona_events(db, user_id)
    data["persona_event_counts"] = await _persona_event_counts(db, user_id)
    return ApiResponse(data={"result": result, "user": data}, message="画像处理已执行")


@router.put("/{user_id}", response_model=ApiResponse)
async def update_user(
    user_id: int,
    update: UserUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """更新用户信息"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    if update.nickname is not None:
        user.nickname = update.nickname
    if update.email is not None and update.email != user.email:
        user.email = update.email
        bump_auth_revision(user)
    if update.profile is not None:
        if update.profile.major is not None:
            user.major = update.profile.major
        if update.profile.target_position is not None:
            user.target_position = update.profile.target_position
        if update.profile.target_city is not None:
            user.target_city = update.profile.target_city
        if update.profile.current_stage is not None:
            user.current_stage = update.profile.current_stage

    await db.commit()
    return ApiResponse(message="更新成功")


@router.put("/{user_id}/status", response_model=ApiResponse)
async def update_user_status(
    user_id: int,
    body: StatusUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """修改用户状态 active / disabled / banned"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    # 校验状态值
    try:
        new_status = UserStatus(body.status)
    except ValueError:
        return ApiResponse(code=400, message=f"无效的状态值: {body.status}")

    if user.status != new_status:
        user.status = new_status
        bump_auth_revision(user)
    await db.commit()
    return ApiResponse(message=f"用户状态已变更为: {new_status.value}")


@router.delete("/{user_id}", response_model=ApiResponse)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """软删除用户（将状态设为 disabled）"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    user.status = UserStatus.DISABLED
    bump_auth_revision(user)
    await db.commit()
    return ApiResponse(message="用户已禁用")
