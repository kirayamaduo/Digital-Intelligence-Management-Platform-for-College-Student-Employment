"""用户端门户路由 — /api/v1/portal

面向普通用户的只读/轻量接口，补齐用户端所需的就业资讯浏览、
概览统计与讨论群创建能力。所有接口均需登录（get_current_user），
不要求管理员权限，区别于 dashboard / users / query/logs 等后台接口。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import (
    Agent,
    ChatMessage,
    ChatRoom,
    ChatRoomMember,
    CrawlRequest,
    DwdCareerArticles,
    DwdJobPost,
    User,
    UserRole,
    UserStatus,
    UserFeedback,
    VectorRecord,
)
from ...data.china_regions import city_to_province, cities_of_province, districts_of_city
from ...schemas.schemas import ApiResponse
from ...ai import vector_store
from ...services.crawl_service import create_crawl_request, execute_crawl
from ...services.notification_service import notify
from ...services.interest_service import batch_recent_interest_keywords
from .chat import RoomCreate
from .friends import are_friends, _relation
from .users import load_manual_tags_bulk

router = APIRouter(prefix="/api/v1/portal", tags=["用户门户"])


@router.get("/overview", response_model=ApiResponse)
async def portal_overview(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """用户端首页概览指标（非管理员可见）。"""
    total_jobs = await db.scalar(select(func.count(DwdJobPost.id))) or 0
    total_articles = await db.scalar(select(func.count(DwdCareerArticles.id))) or 0
    active_agents = await db.scalar(
        select(func.count(Agent.id)).where(Agent.status == "active")
    ) or 0
    active_rooms = await db.scalar(
        select(func.count(ChatRoom.id)).where(ChatRoom.is_active == True)  # noqa: E712
    ) or 0
    return ApiResponse(
        data={
            "total_jobs": total_jobs,
            "total_articles": total_articles,
            "active_agents": active_agents,
            "active_rooms": active_rooms,
        }
    )


@router.get("/job-filters", response_model=ApiResponse)
async def portal_job_filters(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """岗位筛选项：省市区级联 + 类别（仅返回库内有岗位的省/市/区）。"""
    city_counts = {
        r[0]: r[1]
        for r in (await db.execute(
            select(DwdJobPost.city, func.count(DwdJobPost.id))
            .where(DwdJobPost.city != "")
            .group_by(DwdJobPost.city)
        )).all()
    }
    district_rows = (await db.execute(
        select(DwdJobPost.city, DwdJobPost.district, func.count(DwdJobPost.id))
        .where(DwdJobPost.city != "", DwdJobPost.district != "")
        .group_by(DwdJobPost.city, DwdJobPost.district)
    )).all()
    district_map: dict[str, list[str]] = {}
    for c, d, _ in district_rows:
        district_map.setdefault(c, []).append(d)

    province_buckets: dict[str, list[dict]] = {}
    for city, cnt in city_counts.items():
        prov = city_to_province(city) or "其他"
        static_districts = districts_of_city(city)
        db_districts = district_map.get(city, [])
        districts = sorted(set(db_districts) | set(static_districts))
        province_buckets.setdefault(prov, []).append({
            "name": city,
            "job_count": cnt,
            "districts": districts,
        })

    regions = []
    for prov in sorted(province_buckets.keys(), key=lambda x: (x == "其他", x)):
        cities = sorted(province_buckets[prov], key=lambda x: -x["job_count"])
        regions.append({"province": prov, "cities": cities})

    categories = [
        r[0] for r in (
            await db.execute(
                select(DwdJobPost.category).where(DwdJobPost.category != "").distinct().order_by(DwdJobPost.category)
            )
        ).all() if r[0]
    ]
    return ApiResponse(data={"regions": regions, "categories": categories})


@router.get("/jobs", response_model=ApiResponse)
async def portal_jobs(
    keyword: str = Query(None),
    province: str = Query(None, description="省份，如「四川省」"),
    city: str = Query(None),
    district: str = Query(None, description="区县"),
    category: str = Query(None),
    salary_min: float = Query(None, description="最低月薪（K），筛选薪资上限≥该值的岗位"),
    sort: str = Query("latest", description="latest / salary_desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """浏览岗位明细（DWD 层），支持关键词/城市/类别/薪资筛选与排序。"""
    stmt = select(DwdJobPost)
    if keyword:
        stmt = stmt.where(
            or_(
                DwdJobPost.title.like(f"%{keyword}%"),
                DwdJobPost.company.like(f"%{keyword}%"),
                DwdJobPost.category.like(f"%{keyword}%"),
            )
        )
    if province and not city:
        prov_cities = cities_of_province(province)
        if prov_cities:
            stmt = stmt.where(DwdJobPost.city.in_(prov_cities))
    if city:
        stmt = stmt.where(DwdJobPost.city == city)
    if district:
        stmt = stmt.where(DwdJobPost.district == district)
    if category:
        stmt = stmt.where(DwdJobPost.category == category)
    if salary_min is not None:
        stmt = stmt.where(DwdJobPost.salary_max >= salary_min)

    if sort == "salary_desc":
        stmt = stmt.order_by(DwdJobPost.salary_max.desc().nullslast(), DwdJobPost.created_at.desc())
    else:
        stmt = stmt.order_by(DwdJobPost.created_at.desc())

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    offset = (page - 1) * page_size
    result = await db.execute(stmt.offset(offset).limit(page_size))
    items = [
        {
            "id": j.id,
            "title": j.title,
            "company": j.company,
            "city": j.city,
            "district": j.district,
            "category": j.category,
            "salary_min": j.salary_min,
            "salary_max": j.salary_max,
            "education": j.education,
            "experience": j.experience,
            "source": j.source,
            "source_url": j.source_url,
            "publish_date": j.publish_date.isoformat() if j.publish_date else None,
        }
        for j in result.scalars().all()
    ]
    if keyword or city:
        try:
            from ...services.user_event_service import record_user_event
            await record_user_event(
                db,
                user_id=int(current_user["sub"]),
                event_type="job_search",
                content=" ".join(part for part in [keyword or "", city or ""] if part),
                source="portal.jobs",
                metadata={
                    "keyword": keyword,
                    "city": city,
                    "result_count": len(items),
                    "rag_candidate": False,
                },
                auto_process=True,
                commit=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[user-event] job_search skip: {exc}")
    return ApiResponse(data={"total": total, "items": items})


@router.get("/jobs/{job_id}", response_model=ApiResponse)
async def portal_job_detail(
    job_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """岗位详情（站内）。"""
    j = await db.get(DwdJobPost, job_id)
    if not j:
        return ApiResponse(code=404, message="岗位不存在")
    return ApiResponse(data={
        "id": j.id,
        "title": j.title,
        "company": j.company,
        "city": j.city,
        "district": j.district,
        "category": j.category,
        "salary_min": j.salary_min,
        "salary_max": j.salary_max,
        "education": j.education,
        "experience": j.experience,
        "description": j.description,
        "source": j.source,
        "source_url": j.source_url,
        "publish_date": j.publish_date.isoformat() if j.publish_date else None,
    })


@router.get("/articles", response_model=ApiResponse)
async def portal_articles(
    keyword: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """浏览政策/资讯明细（DWD 层）。"""
    stmt = select(DwdCareerArticles)
    if keyword:
        stmt = stmt.where(
            or_(
                DwdCareerArticles.title.like(f"%{keyword}%"),
                DwdCareerArticles.summary.like(f"%{keyword}%"),
            )
        )

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    offset = (page - 1) * page_size
    result = await db.execute(
        stmt.order_by(DwdCareerArticles.created_at.desc()).offset(offset).limit(page_size)
    )
    items = [
        {
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "source": a.source,
            "source_url": a.source_url,
            "tags": a.tags or [],
            "publish_date": a.publish_date.isoformat() if a.publish_date else None,
        }
        for a in result.scalars().all()
    ]
    if keyword:
        try:
            from ...services.user_event_service import record_user_event
            await record_user_event(
                db,
                user_id=int(current_user["sub"]),
                event_type="article_search",
                content=keyword,
                source="portal.articles",
                metadata={
                    "keyword": keyword,
                    "result_count": len(items),
                    "rag_candidate": True,
                },
                auto_process=True,
                commit=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[user-event] article_search skip: {exc}")
    return ApiResponse(data={"total": total, "items": items})


@router.post("/rooms", response_model=ApiResponse)
async def portal_create_room(
    body: RoomCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """普通用户创建讨论群并自动加入（FR-CHAT-001/002）。

    与后台 /api/v1/chat/rooms（仅管理员）区分：此接口面向登录用户，
    仅允许创建 group 类型讨论群。
    """
    room = ChatRoom(
        name=body.name,
        description=body.description,
        room_type="group",
        tags=body.tags,
        is_active=True,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)

    member = ChatRoomMember(room_id=room.id, user_id=int(current_user["sub"]))
    db.add(member)
    await db.commit()

    return ApiResponse(data={"id": room.id, "name": room.name})


# ---------- 智能撮合：相似同学 ----------

@router.get("/recommended-users", response_model=ApiResponse)
async def recommended_users(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """基于画像相似度 + 近期行为推荐同学（FR-MATCH-001/003）。

    相似度规则：专业 +3、意向城市 +3、目标岗位 +3、当前阶段 +1，
    技能关键词每命中一个（上限 3），近期关注关键词重合（上限 2）。
    再叠加向量余弦相似度（有真实语义向量时用语义向量，否则回退到
    内置哈希词袋向量），按 0.6 规则 + 0.4 向量 加权，返回降序前 10 位。
    """
    me_id = int(current_user["sub"])
    me = await db.get(User, me_id)
    if not me:
        return ApiResponse(data=[])

    result = await db.execute(
        select(User)
        .where(
            User.id != me_id,
            User.role == UserRole.USER,
            User.status == UserStatus.ACTIVE,
            User.username != "__ai__",
        )
        .order_by(User.id.asc())
    )
    candidates = result.scalars().all()
    my_skills = {s.lower() for s in (me.skills or [])}

    all_ids = [me_id] + [u.id for u in candidates]

    # 批量取近期行为兴趣关键词（一次查询，避免逐用户查 UserEvent 的 N+1）
    keyword_map = await batch_recent_interest_keywords(db, all_ids)
    my_keywords = set(keyword_map.get(me_id, []))

    # 批量取自贴标签，让「我的标签」真正参与撮合（重合加分 + 进入向量文本）
    tag_map = await load_manual_tags_bulk(db, all_ids)
    my_tags = {t.lower() for t in tag_map.get(me_id, [])}

    # 批量取已缓存的向量（可能是 Windows/GPU 批处理写入的真实语义向量，
    # 也可能是历史哈希向量），避免逐用户查 VectorRecord 的 N+1
    stored_rows = (
        await db.execute(
            select(VectorRecord.ref_id, VectorRecord.vector, VectorRecord.backend, VectorRecord.dim).where(
                VectorRecord.ref_type == "user", VectorRecord.ref_id.in_(all_ids)
            )
        )
    ).all()
    stored_by_id = {ref_id: (vec, backend) for ref_id, vec, backend, dim in stored_rows if vec}

    def is_semantic(backend: str | None) -> bool:
        return bool(backend) and backend != "hash"

    # 我的向量：优先用缓存里的真实语义向量；没有就现算哈希向量兜底
    # 哈希兜底文本纳入自贴标签，让「我的标签」也影响画像语义相似度
    me_stored_vec, me_stored_backend = stored_by_id.get(me_id, (None, None))
    me_hash_vec = vector_store.embed(
        vector_store.user_profile_text(me, extra_keywords=list(my_keywords) + list(tag_map.get(me_id, [])))
    )

    RULE_MAX = 18.0  # 规则满分（用于归一化）：3+3+3+1+3+2+3(标签)

    scored = []
    for u in candidates:
        rule = 0
        reasons = []
        if me.major and u.major and me.major == u.major:
            rule += 3
            reasons.append(f"同专业 · {u.major}")
        if me.target_city and u.target_city and me.target_city == u.target_city:
            rule += 3
            reasons.append(f"同城 · {u.target_city}")
        if me.target_position and u.target_position and me.target_position == u.target_position:
            rule += 3
            reasons.append(f"同岗位方向 · {u.target_position}")
        if me.current_stage and u.current_stage and me.current_stage == u.current_stage:
            rule += 1
            reasons.append(u.current_stage)
        skill_overlap = my_skills & {s.lower() for s in (u.skills or [])}
        if skill_overlap:
            rule += min(len(skill_overlap), 3)
            reasons.append("技能：" + "、".join(list(skill_overlap)[:3]))

        u_keywords = set(keyword_map.get(u.id, []))
        keyword_overlap = my_keywords & u_keywords
        if keyword_overlap:
            rule += min(len(keyword_overlap), 2)
            reasons.append("近期都在关注：" + "、".join(list(keyword_overlap)[:3]))

        u_tags = tag_map.get(u.id, [])
        tag_overlap = my_tags & {t.lower() for t in u_tags}
        if tag_overlap:
            rule += min(len(tag_overlap), 3)
            # 用对方原始大小写展示标签
            shown = [t for t in u_tags if t.lower() in tag_overlap][:3]
            reasons.append("共同标签：" + "、".join(shown))

        # 向量相似度：双方都有真实语义向量且维度一致才用语义向量比较，
        # 否则统一回退到哈希向量比较（保证两边口径一致，避免维度不匹配时误判为 0）
        u_stored_vec, u_stored_backend = stored_by_id.get(u.id, (None, None))
        if (
            me_stored_vec is not None
            and u_stored_vec is not None
            and is_semantic(me_stored_backend)
            and is_semantic(u_stored_backend)
            and len(me_stored_vec) == len(u_stored_vec)
        ):
            vec_sim = max(0.0, vector_store.cosine(me_stored_vec, u_stored_vec))
            vec_backend = me_stored_backend
        else:
            u_hash_vec = vector_store.embed(
                vector_store.user_profile_text(u, extra_keywords=list(u_keywords) + list(u_tags))
            )
            vec_sim = max(0.0, vector_store.cosine(me_hash_vec, u_hash_vec))
            vec_backend = "hash"

        rule_norm = min(rule / RULE_MAX, 1.0)
        blended = 0.6 * rule_norm + 0.4 * vec_sim
        if vec_sim >= 0.5 and not skill_overlap and not keyword_overlap:
            reasons.append("画像语义相近" if vec_backend != "hash" else "画像关键词相近")

        scored.append(
            {
                "id": u.id,
                "nickname": u.nickname,
                "username": u.username,
                "avatar": u.avatar or "",
                "major": u.major,
                "target_city": u.target_city,
                "target_position": u.target_position,
                "current_stage": u.current_stage,
                "skills": u.skills or [],
                "score": round(blended * 100),
                "rule_score": rule,
                "vector_sim": round(vec_sim, 3),
                "vector_backend": vec_backend,
                "reason": "、".join(reasons) if reasons else "新同学，欢迎结识",
                "relation": await _relation(db, me_id, u.id),
            }
        )

    scored.sort(key=lambda x: (x["score"], x["rule_score"]), reverse=True)
    return ApiResponse(data=scored[:10])


# ---------- 智能撮合：人岗匹配 ----------

@router.get("/recommended-jobs", response_model=ApiResponse)
async def recommended_jobs(
    limit: int = Query(10, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """基于用户画像的智能岗位推荐（人岗匹配）。

    每个岗位返回适配分（match_score）、命中技能、技能缺口（missing_skills）与匹配原因，
    技能缺口即「要投这个岗位你还差哪些技能」，可直接指导下一步学习/简历补强。
    已加入投递追踪的岗位会被排除，避免重复推荐。
    """
    from ...services.job_match_service import recommend_jobs as _recommend_jobs
    from ...models.models import JobApplication

    me_id = int(current_user["sub"])
    me = await db.get(User, me_id)
    if not me:
        return ApiResponse(data={"items": [], "profile_ready": False})

    applied_ids = set(
        (await db.execute(
            select(JobApplication.job_id).where(JobApplication.user_id == me_id)
        )).scalars().all()
    )

    interest = await batch_recent_interest_keywords(db, [me_id])
    extra_keywords = interest.get(me_id, [])

    items = await _recommend_jobs(
        db, me, limit=limit, exclude_ids=applied_ids, extra_keywords=extra_keywords
    )
    profile_ready = bool(me.target_position or me.target_city or (me.skills if isinstance(me.skills, list) else []))
    return ApiResponse(data={"items": items, "profile_ready": profile_ready})


@router.get("/skill-gap", response_model=ApiResponse)
async def skill_gap(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """技能缺口雷达：目标方向岗位聚合出市场最需要的技能、你已具备与最该补齐的技能。"""
    from ...services.job_match_service import analyze_skill_gap

    me = await db.get(User, int(current_user["sub"]))
    if not me:
        return ApiResponse(code=404, message="用户不存在")
    data = await analyze_skill_gap(db, me)
    return ApiResponse(data=data)


@router.get("/jobs/{job_id}/profile-match", response_model=ApiResponse)
async def job_profile_match(
    job_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """岗位详情页画像速配：即时返回适配分 + 命中/缺口技能（无需先建简历）。"""
    from ...services.job_match_service import match_single_job

    me = await db.get(User, int(current_user["sub"]))
    if not me:
        return ApiResponse(code=404, message="用户不存在")
    job = await db.get(DwdJobPost, job_id)
    if not job:
        return ApiResponse(code=404, message="岗位不存在")
    data = await match_single_job(db, me, job)
    return ApiResponse(data=data)


# ---------- 单聊（1:1 私信） ----------

async def _find_direct_room(db: AsyncSession, user_a: int, user_b: int) -> int | None:
    """查找两位用户之间已存在的单聊房间 id。"""
    my_rooms = select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user_a)
    result = await db.execute(
        select(ChatRoom.id)
        .join(ChatRoomMember, ChatRoomMember.room_id == ChatRoom.id)
        .where(
            ChatRoom.room_type == "single",
            ChatRoom.id.in_(my_rooms),
            ChatRoomMember.user_id == user_b,
        )
        .limit(1)
    )
    return result.scalars().first()


@router.post("/direct/{target_user_id}", response_model=ApiResponse)
async def open_direct_chat(
    target_user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取或创建与某位同学的单聊会话（FR-CHAT-001）。"""
    me_id = int(current_user["sub"])
    if target_user_id == me_id:
        raise HTTPException(status_code=400, detail="不能与自己创建单聊")

    target = await db.get(User, target_user_id)
    if not target or target.status != UserStatus.ACTIVE or target.username == "__ai__":
        raise HTTPException(status_code=404, detail="对方不存在或不可用")

    if not await are_friends(db, me_id, target_user_id):
        raise HTTPException(status_code=403, detail="仅好友之间可发起私聊，请先添加对方为好友")

    existing = await _find_direct_room(db, me_id, target_user_id)
    if existing:
        return ApiResponse(
            data={
                "id": existing,
                "peer_id": target.id,
                "peer_name": target.nickname or target.username,
                "peer_avatar": target.avatar or "",
            }
        )

    me = await db.get(User, me_id)
    room = ChatRoom(
        name=f"{(me.nickname or me.username)} · {(target.nickname or target.username)}",
        description="单聊会话",
        room_type="single",
        tags=[],
        is_active=True,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)

    db.add_all([
        ChatRoomMember(room_id=room.id, user_id=me_id),
        ChatRoomMember(room_id=room.id, user_id=target_user_id),
    ])
    await db.commit()

    return ApiResponse(
        data={
            "id": room.id,
            "peer_id": target.id,
            "peer_name": target.nickname or target.username,
            "peer_avatar": target.avatar or "",
        }
    )


@router.get("/direct", response_model=ApiResponse)
async def list_direct_chats(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """当前用户的单聊会话列表，含对方信息与最新一条消息预览。"""
    me_id = int(current_user["sub"])
    rooms_result = await db.execute(
        select(ChatRoom)
        .join(ChatRoomMember, ChatRoomMember.room_id == ChatRoom.id)
        .where(ChatRoom.room_type == "single", ChatRoomMember.user_id == me_id, ChatRoom.is_active == True)  # noqa: E712
        .order_by(ChatRoom.created_at.desc())
    )
    rooms = rooms_result.scalars().all()

    items = []
    for room in rooms:
        peer_result = await db.execute(
            select(User)
            .join(ChatRoomMember, ChatRoomMember.user_id == User.id)
            .where(ChatRoomMember.room_id == room.id, User.id != me_id)
            .limit(1)
        )
        peer = peer_result.scalar_one_or_none()
        last_result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.room_id == room.id)
            .order_by(ChatMessage.id.desc())
            .limit(1)
        )
        last = last_result.scalar_one_or_none()
        last_preview = ""
        if last:
            if last.is_recalled:
                last_preview = "[消息已撤回]"
            elif last.message_type == "image":
                last_preview = "[图片]"
            else:
                last_preview = last.content
        items.append(
            {
                "id": room.id,
                "peer_id": peer.id if peer else None,
                "peer_name": (peer.nickname or peer.username) if peer else "对方",
                "peer_avatar": (peer.avatar or "") if peer else "",
                "last_message": last_preview,
                "last_time": last.created_at.isoformat() if last and last.created_at else None,
            }
        )

    items.sort(key=lambda x: x["last_time"] or "", reverse=True)
    return ApiResponse(data=items)


# ---------- 意见反馈 ----------

class FeedbackBody(BaseModel):
    content: str = Field(..., min_length=5, max_length=1000)
    category: str = Field("general", max_length=30)


@router.post("/feedback", response_model=ApiResponse)
async def submit_feedback(
    body: FeedbackBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交意见反馈，并通知管理员。"""
    uid = int(current_user["sub"])
    row = UserFeedback(user_id=uid, category=body.category, content=body.content.strip())
    db.add(row)
    await db.commit()
    await db.refresh(row)

    me = await db.get(User, uid)
    name = (me.nickname or me.username) if me else "用户"
    admins = (await db.execute(
        select(User.id).where(User.role == UserRole.ADMIN, User.status == UserStatus.ACTIVE)
    )).scalars().all()
    for aid in admins:
        await notify(
            db, aid,
            title="收到用户反馈",
            content=f"{name}：{body.content.strip()[:120]}",
            ntype="system",
            link="/dashboard",
        )
    return ApiResponse(message="感谢反馈，我们已收到", data={"id": row.id})


# ---------- 按需爬取申请 ----------

class CrawlReq(BaseModel):
    url: str = Field(..., min_length=4, max_length=500)
    reason: str = Field("", max_length=300)
    origin: str = "api"


def _crawl_to_dict(r: CrawlRequest) -> dict:
    return {
        "id": r.id,
        "user_id": r.user_id,
        "url": r.url,
        "reason": r.reason,
        "status": r.status,
        "risk_level": r.risk_level,
        "risk_note": r.risk_note,
        "result_summary": r.result_summary,
        "origin": r.origin,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
    }


@router.post("/crawl-requests", response_model=ApiResponse)
async def submit_crawl_request(
    body: CrawlReq,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """用户申请爬取未收录网站；过安全闸，安全则立即受控抓取。"""
    res = await create_crawl_request(
        db,
        int(current_user["sub"]),
        body.url,
        body.reason,
        origin=body.origin or "api",
        auto_execute=True,
    )
    try:
        from ...services.user_event_service import record_user_event
        await record_user_event(
            db,
            user_id=int(current_user["sub"]),
            event_type="article_search",
            content=f"{body.reason} {body.url}".strip(),
            source="crawl_request",
            source_id=res.get("id", ""),
            metadata={
                "url": body.url,
                "reason": body.reason,
                "origin": body.origin,
                "status": res.get("status"),
                "rag_candidate": True,
            },
            auto_process=True,
            commit=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[user-event] crawl_request skip: {exc}")
    return ApiResponse(data=res)


@router.get("/crawl-requests", response_model=ApiResponse)
async def my_crawl_requests(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的爬取申请记录。"""
    rows = (
        await db.execute(
            select(CrawlRequest)
            .where(CrawlRequest.user_id == int(current_user["sub"]))
            .order_by(CrawlRequest.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return ApiResponse(data=[_crawl_to_dict(r) for r in rows])


@router.get("/crawl-requests/pending", response_model=ApiResponse)
async def pending_crawl_requests(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """管理员：待人工复核的爬取申请。"""
    rows = (
        await db.execute(
            select(CrawlRequest)
            .where(CrawlRequest.status == "pending")
            .order_by(CrawlRequest.created_at.desc())
        )
    ).scalars().all()
    return ApiResponse(data=[_crawl_to_dict(r) for r in rows])


@router.post("/crawl-requests/{req_id}/approve", response_model=ApiResponse)
async def approve_crawl_request(
    req_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """管理员通过并立即执行爬取。"""
    req = await db.get(CrawlRequest, req_id)
    if not req:
        return ApiResponse(code=404, message="申请不存在")
    if req.status not in ("pending", "approved"):
        return ApiResponse(code=400, message=f"当前状态不可执行: {req.status}")
    req.status = "approved"
    req.reviewed_at = datetime.now(timezone.utc)
    await db.commit()
    try:
        summary = await execute_crawl(db, req)
        await notify(
            db, req.user_id,
            title="采集申请已通过并完成",
            content=f"你申请采集的 {req.url} 已通过审核并完成抓取。{summary}",
            ntype="crawl", link="/query",
        )
        return ApiResponse(message="已执行", data={"id": req.id, "summary": summary})
    except Exception as exc:  # noqa: BLE001
        req.status = "failed"
        req.risk_note = str(exc)[:200]
        await db.commit()
        await notify(
            db, req.user_id,
            title="采集申请执行失败",
            content=f"你申请采集的 {req.url} 执行失败：{str(exc)[:150]}",
            ntype="crawl", link="/query",
        )
        return ApiResponse(code=500, message="执行失败", data={"error": str(exc)[:200]})


@router.post("/crawl-requests/{req_id}/reject", response_model=ApiResponse)
async def reject_crawl_request(
    req_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """管理员驳回爬取申请。"""
    req = await db.get(CrawlRequest, req_id)
    if not req:
        return ApiResponse(code=404, message="申请不存在")
    req.status = "rejected"
    req.risk_note = "管理员驳回"
    req.reviewed_at = datetime.now(timezone.utc)
    await db.commit()
    await notify(
        db, req.user_id,
        title="采集申请未通过",
        content=f"你申请采集的 {req.url} 未通过人工审核。如有疑问可重新提交或联系管理员。",
        ntype="crawl", link="/query",
    )
    return ApiResponse(message="已驳回")
