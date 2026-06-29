#!/usr/bin/env python
"""Seed large realistic vector data and verify vector/RAG health.

This script appends realistic test data to the configured database, then runs
the platform vectorization loop and basic retrieval probes.

Examples:
    python scripts/seed_massive_vector_data.py --scale 2000
    python scripts/seed_massive_vector_data.py --scale 500 --reset-source
    python scripts/seed_massive_vector_data.py --jobs 3000 --articles 1000 --users 500 --events 1500
"""
from __future__ import annotations

import argparse
import asyncio
import os
import random
import sys
from datetime import date, datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser(description="Seed large realistic vector/RAG data.")
parser.add_argument("--scale", type=int, default=1000, help="Default size used when specific counts are omitted.")
parser.add_argument("--jobs", type=int, default=None)
parser.add_argument("--articles", type=int, default=None)
parser.add_argument("--ods", type=int, default=None)
parser.add_argument("--users", type=int, default=None)
parser.add_argument("--events", type=int, default=None)
parser.add_argument("--batch", type=int, default=300)
parser.add_argument("--persona-loops", type=int, default=3, help="How many background persona batches to run for verification.")
parser.add_argument("--persona-users", type=int, default=20, help="Max users processed per persona batch.")
parser.add_argument("--reset-source", action="store_true", help="Remove data previously created by this script.")
parser.add_argument("--use-ollama", action="store_true", help="Use configured Ollama embedding instead of fast local hashing.")
args = parser.parse_args()

if not args.use_ollama:
    os.environ["OLLAMA_EMBEDDING_MODEL"] = ""
os.environ["DEBUG"] = "false"

from sqlalchemy import delete, func, select  # noqa: E402

from app.ai import vector_store  # noqa: E402
from app.db.database import async_session_factory, close_db, init_db  # noqa: E402
from app.models.models import (  # noqa: E402
    ChatMessage,
    ChatRoom,
    ChatRoomMember,
    CareerAssessment,
    CrawlRequest,
    DataSource,
    DataQueryLog,
    DwdCareerArticles,
    DwdJobPost,
    Favorite,
    Friendship,
    InterviewSession,
    KnowledgeChunk,
    KnowledgeVector,
    LlmUsageLog,
    LoginLog,
    Notification,
    OddsCollectedRecord,
    Resume,
    User,
    UserEvent,
    UserFeedback,
    UserRole,
    VectorRecord,
    JobApplication,
)
from app.services.knowledge_index_service import index_all_pending, search_knowledge  # noqa: E402
from app.services.user_event_service import process_due_user_events

MARKER = "massive_vector_seed_v1"
RUN_ID = datetime.now().strftime("%Y%m%d%H%M%S")

CITIES = ["成都", "重庆", "北京", "上海", "深圳", "广州", "杭州", "武汉", "西安", "南京", "苏州", "长沙"]
POSITIONS = [
    ("数据分析师", "数据分析", ["SQL", "Python", "Tableau", "业务指标", "A/B测试"]),
    ("Java后端工程师", "后端开发", ["Java", "Spring Boot", "MySQL", "Redis", "微服务"]),
    ("前端开发工程师", "前端开发", ["Vue", "TypeScript", "React", "小程序", "工程化"]),
    ("算法工程师", "人工智能", ["Python", "PyTorch", "机器学习", "NLP", "特征工程"]),
    ("产品经理", "产品", ["用户调研", "竞品分析", "原型设计", "数据复盘", "需求文档"]),
    ("运维开发工程师", "运维", ["Linux", "Docker", "Kubernetes", "CI/CD", "Prometheus"]),
]
COMPANY_PREFIX = ["星河", "云舟", "智造", "青蓝", "数聚", "锦城", "启明", "天府", "高新", "远航"]
COMPANY_SUFFIX = ["科技", "智能", "数据", "软件", "信息", "网络", "研究院", "创新中心"]
POLICY_TOPICS = [
    "高校毕业生就业见习补贴",
    "重点群体创业担保贷款",
    "数字经济人才专项招聘",
    "基层就业项目报名指南",
    "人工智能产业人才培养计划",
    "大学生职业技能提升行动",
]
ROOMS = [
    ("画像样本-成都数据分析求职群", "成都数据分析、BI、增长分析方向同学交流", ["成都", "数据分析", MARKER]),
    ("画像样本-AI产品与知识库运营群", "AI产品、知识库运营、RAG应用项目交流", ["AI产品", "知识库", MARKER]),
    ("画像样本-后端与云原生面试群", "Java、Spring Boot、Docker、Kubernetes 面试复盘", ["后端", "云原生", MARKER]),
]


def count_arg(name: str, ratio: float) -> int:
    explicit = getattr(args, name)
    return explicit if explicit is not None else max(1, int(args.scale * ratio))


TARGETS = {
    "jobs": count_arg("jobs", 1.0),
    "articles": count_arg("articles", 0.35),
    "ods": count_arg("ods", 0.25),
    "users": count_arg("users", 0.2),
    "events": count_arg("events", 0.6),
}


def chunks(seq: list, size: int):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def job_payload(i: int) -> DwdJobPost:
    city = CITIES[i % len(CITIES)]
    title, category, skills = POSITIONS[i % len(POSITIONS)]
    company = f"{city}{COMPANY_PREFIX[i % len(COMPANY_PREFIX)]}{COMPANY_SUFFIX[(i // 3) % len(COMPANY_SUFFIX)]}有限公司"
    salary_min = 5 + (i % 12)
    salary_max = salary_min + 4 + (i % 8)
    skill_text = "、".join(skills)
    description = (
        f"{company}招聘{title}，工作地点{city}。岗位要求熟悉{skill_text}，"
        f"能参与真实业务项目、数据治理、系统设计或用户增长分析。"
        f"适合应届生和1-3年经验候选人，提供导师带教、项目复盘和职业发展通道。"
    )
    return DwdJobPost(
        title=f"{title}（{city}校招/实习）",
        company=company,
        salary_min=salary_min,
        salary_max=salary_max,
        city=city,
        district=f"高新区{i % 6 + 1}片区",
        education="本科",
        experience="应届/1-3年",
        category=category,
        description=description,
        source=MARKER,
        source_url=f"https://example.edu.cn/{MARKER}/jobs/{i}",
        publish_date=date.today(),
    )


def article_payload(i: int) -> DwdCareerArticles:
    city = CITIES[i % len(CITIES)]
    topic = POLICY_TOPICS[i % len(POLICY_TOPICS)]
    _, category, skills = POSITIONS[(i + 2) % len(POSITIONS)]
    skill_text = "、".join(skills[:3])
    title = f"{city}{topic}：面向{category}方向毕业生"
    summary = f"{city}发布{topic}，鼓励高校毕业生进入{category}相关岗位。"
    content = (
        f"{summary} 重点支持掌握{skill_text}等能力的学生参与见习、培训和企业项目。"
        f"政策强调岗位推荐、补贴申领、职业指导和校企合作闭环，企业需提供真实项目和导师反馈。"
    )
    return DwdCareerArticles(
        title=title,
        summary=summary,
        content=content,
        source=MARKER,
        source_url=f"https://example.gov.cn/{MARKER}/policy/{i}",
        publish_date=date.today(),
        tags=[city, topic, category],
    )


def ods_payload(i: int, source_id: int) -> OddsCollectedRecord:
    city = CITIES[i % len(CITIES)]
    title, category, skills = POSITIONS[(i + 1) % len(POSITIONS)]
    return OddsCollectedRecord(
        source_id=source_id,
        raw_content=(
            f"原始采集记录 {i}: {city}企业发布{title}岗位，方向为{category}，"
            f"关键词包括{'、'.join(skills)}，薪资区间{6 + i % 10}-{12 + i % 12}K。"
        ),
        url=f"https://crawler.example.cn/{MARKER}/raw/{i}",
        etag=f"{MARKER}-{i}",
        processed=False,
    )


def user_payload(i: int) -> User:
    title, _, skills = POSITIONS[i % len(POSITIONS)]
    city = CITIES[(i * 3) % len(CITIES)]
    username = f"massive_{RUN_ID}_{i:05d}"
    return User(
        username=username,
        email=f"{username}@example.test",
        hashed_password="massive-seed-no-login",
        nickname=f"向量测试用户{i:05d}",
        role=UserRole.USER,
        major=random.choice(["计算机科学与技术", "软件工程", "信息管理与信息系统", "数据科学与大数据技术", "电子信息工程"]),
        target_city=city,
        target_position=title,
        current_stage=random.choice(["大三", "大四", "应届生", "研一", "研二"]),
        skills=skills,
    )


def event_payload(i: int, user_id: int) -> UserEvent:
    title, _, skills = POSITIONS[i % len(POSITIONS)]
    city = CITIES[(i * 5) % len(CITIES)]
    event_type = random.choice(["search_query", "job_view", "job_apply_click", "article_view"])
    content = (
        f"{city} {title} {' '.join(skills)} 面试 项目经验 薪资 政策支持"
        if event_type == "search_query"
        else f"用户关注{city}{title}方向，重点查看{'、'.join(skills)}和就业见习政策。"
    )
    return UserEvent(
        user_id=user_id,
        event_type=event_type,
        content=content,
        source=MARKER,
        source_id=str(i),
        metadata_json={
            "rag_candidate": True,
            "title": f"{city}{title}行为样本",
            "url": f"https://example.edu.cn/{MARKER}/events/{i}",
            "visible_in": "activity",
        },
    )


def chat_content(i: int, user: User) -> str:
    skill_text = "、".join(user.skills or [])
    templates = [
        f"我想在{user.target_city}找{user.target_position}岗位，最近在补{skill_text}，希望简历项目能更贴近真实业务。",
        f"今天看了几个{user.target_position}岗位，感觉都要求{skill_text}，有没有适合应届生练手的项目？",
        f"我比较关注{user.target_city}的校招和实习机会，期望能拿到导师带教、能做数据复盘的团队。",
        f"准备面试{user.target_position}，想重点练一下项目表达、业务指标和技术细节。",
    ]
    return templates[i % len(templates)]


def query_question(i: int, user: User) -> str:
    return (
        f"{user.target_city}{user.target_position}岗位最近有哪些要求？"
        f"需要哪些技能，薪资大概多少，适合{user.current_stage}吗？"
    )


async def reset_seed_data(db) -> None:
    job_ids = [row[0] for row in (await db.execute(select(DwdJobPost.id).where(DwdJobPost.source == MARKER))).all()]
    article_ids = [row[0] for row in (await db.execute(select(DwdCareerArticles.id).where(DwdCareerArticles.source == MARKER))).all()]
    event_ids = [row[0] for row in (await db.execute(select(UserEvent.id).where(UserEvent.source == MARKER))).all()]
    user_ids = [row[0] for row in (await db.execute(select(User.id).where(User.email.like("%@example.test")))).all()]
    ods_ids = [
        row[0]
        for row in (
            await db.execute(
                select(OddsCollectedRecord.id)
                .where(OddsCollectedRecord.etag.like(f"{MARKER}-%"))
            )
        ).all()
    ]
    room_ids = [
        row[0]
        for row in (
            await db.execute(select(ChatRoom.id).where(ChatRoom.name.like("画像样本-%")))
        ).all()
    ]
    query_ids = [
        row[0]
        for row in (
            await db.execute(
                select(DataQueryLog.id).where(DataQueryLog.generated_sql.like(f"%{MARKER}%"))
            )
        ).all()
    ]

    source_pairs = [
        ("job", job_ids),
        ("article", article_ids),
        ("user_event", event_ids),
        ("ods", ods_ids),
    ]
    for source_type, ids in source_pairs:
        if not ids:
            continue
        chunk_ids = [
            row[0]
            for row in (
                await db.execute(
                    select(KnowledgeChunk.id).where(
                        KnowledgeChunk.source_type == source_type,
                        KnowledgeChunk.source_id.in_(ids),
                    )
                )
            ).all()
        ]
        if chunk_ids:
            await db.execute(delete(KnowledgeVector).where(KnowledgeVector.chunk_id.in_(chunk_ids)))
            await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.id.in_(chunk_ids)))
        await db.execute(delete(VectorRecord).where(VectorRecord.ref_type == source_type, VectorRecord.ref_id.in_(ids)))

    if user_ids:
        await db.execute(delete(VectorRecord).where(VectorRecord.ref_type == "user", VectorRecord.ref_id.in_(user_ids)))
        await db.execute(delete(LoginLog).where(LoginLog.user_id.in_(user_ids)))
        await db.execute(delete(CrawlRequest).where(CrawlRequest.user_id.in_(user_ids)))
        await db.execute(delete(Resume).where(Resume.user_id.in_(user_ids)))
        await db.execute(delete(ChatMessage).where(ChatMessage.user_id.in_(user_ids)))
        await db.execute(
            delete(Friendship).where(
                (Friendship.from_user_id.in_(user_ids)) | (Friendship.to_user_id.in_(user_ids))
            )
        )
        await db.execute(delete(JobApplication).where(JobApplication.user_id.in_(user_ids)))
        await db.execute(delete(Favorite).where(Favorite.user_id.in_(user_ids)))
        await db.execute(delete(LlmUsageLog).where(LlmUsageLog.user_id.in_(user_ids)))
        await db.execute(delete(Notification).where(Notification.user_id.in_(user_ids)))
        await db.execute(delete(InterviewSession).where(InterviewSession.user_id.in_(user_ids)))
        await db.execute(delete(CareerAssessment).where(CareerAssessment.user_id.in_(user_ids)))
        await db.execute(delete(UserFeedback).where(UserFeedback.user_id.in_(user_ids)))
        await db.execute(delete(UserEvent).where(UserEvent.user_id.in_(user_ids)))
        await db.execute(delete(DataQueryLog).where(DataQueryLog.user_id.in_(user_ids)))
        if room_ids:
            await db.execute(delete(ChatRoomMember).where(ChatRoomMember.user_id.in_(user_ids)))
        await db.execute(delete(User).where(User.id.in_(user_ids)))
    if room_ids:
        await db.execute(delete(ChatMessage).where(ChatMessage.room_id.in_(room_ids)))
        await db.execute(delete(ChatRoomMember).where(ChatRoomMember.room_id.in_(room_ids)))
        await db.execute(delete(ChatRoom).where(ChatRoom.id.in_(room_ids)))
    if query_ids:
        await db.execute(delete(DataQueryLog).where(DataQueryLog.id.in_(query_ids)))
    if event_ids:
        await db.execute(delete(UserEvent).where(UserEvent.id.in_(event_ids)))
    if ods_ids:
        await db.execute(delete(OddsCollectedRecord).where(OddsCollectedRecord.id.in_(ods_ids)))
    if job_ids:
        await db.execute(delete(DwdJobPost).where(DwdJobPost.id.in_(job_ids)))
    if article_ids:
        await db.execute(delete(DwdCareerArticles).where(DwdCareerArticles.id.in_(article_ids)))
    await db.execute(delete(DataSource).where(DataSource.name == MARKER))
    await db.commit()


async def add_in_batches(db, rows: list, label: str) -> None:
    done = 0
    for part in chunks(rows, args.batch):
        db.add_all(part)
        await db.commit()
        done += len(part)
        print(f"seeded {label}: {done}/{len(rows)}")


async def seed_visible_user_activity(db, users: list[User]) -> dict[str, int]:
    rooms: list[ChatRoom] = []
    for name, description, tags in ROOMS:
        room = ChatRoom(name=name, description=description, room_type="group", tags=tags, is_active=True)
        db.add(room)
        rooms.append(room)
    await db.flush()

    memberships: list[ChatRoomMember] = []
    messages: list[ChatMessage] = []
    query_logs: list[DataQueryLog] = []
    events: list[UserEvent] = []

    for idx, user in enumerate(users):
        room = rooms[idx % len(rooms)]
        memberships.append(ChatRoomMember(room_id=room.id, user_id=user.id))
        for turn in range(3):
            message = ChatMessage(
                room_id=room.id,
                user_id=user.id,
                content=chat_content(idx + turn, user),
            )
            messages.append(message)

        question = query_question(idx, user)
        query_logs.append(
            DataQueryLog(
                user_id=user.id,
                question=question,
                generated_sql=f"-- {MARKER}\nSELECT * FROM dwd_job_posts WHERE city = '{user.target_city}' LIMIT 20",
                result_preview={
                    "rows": [
                        {
                            "title": user.target_position,
                            "city": user.target_city,
                            "skills": user.skills or [],
                        }
                    ]
                },
                explanation=f"根据{user.target_city}、{user.target_position}和技能画像查询岗位趋势。",
                chart_type="table",
                status="success",
            )
        )

    db.add_all(memberships + messages + query_logs)
    await db.flush()

    for message in messages:
        room = next((item for item in rooms if item.id == message.room_id), None)
        events.append(
            UserEvent(
                user_id=message.user_id,
                event_type="chat_message",
                content=message.content,
                source="chat",
                source_id=str(message.id),
                metadata_json={
                    "rag_candidate": True,
                    "room_id": message.room_id,
                    "room_name": room.name if room else "",
                    "title": "群聊画像来源",
                    "visible_in": "admin_chat",
                },
            )
        )

    for log in query_logs:
        events.append(
            UserEvent(
                user_id=log.user_id,
                event_type="data_query",
                content=log.question,
                source="query",
                source_id=str(log.id),
                metadata_json={
                    "rag_candidate": True,
                    "title": "智能问数画像来源",
                    "visible_in": "query_logs",
                    "chart_type": log.chart_type,
                },
            )
        )

    for idx, user in enumerate(users):
        title, _, skills = POSITIONS[idx % len(POSITIONS)]
        events.append(
            UserEvent(
                user_id=user.id,
                event_type="job_view",
                content=f"浏览{user.target_city}{title}岗位，关注{'、'.join(skills)}、薪资、实习转正和项目经验。",
                source=MARKER,
                source_id=f"job_view_{idx}",
                metadata_json={"rag_candidate": True, "action": "view_job", "title": title, "visible_in": "activity"},
            )
        )
        events.append(
            UserEvent(
                user_id=user.id,
                event_type="job_apply_click",
                content=f"点击投递{user.target_city}{title}岗位，期望获得面试机会。",
                source=MARKER,
                source_id=f"job_apply_{idx}",
                metadata_json={"rag_candidate": True, "action": "apply_job", "title": title, "visible_in": "activity"},
            )
        )

    db.add_all(events)
    await db.commit()
    return {
        "rooms": len(rooms),
        "memberships": len(memberships),
        "messages": len(messages),
        "query_logs": len(query_logs),
        "events": len(events),
    }


async def run_indexer(db) -> dict[str, int]:
    totals = {"job": 0, "article": 0, "ods": 0, "user_event": 0}
    while True:
        result = await index_all_pending(db, limit_each=args.batch)
        for key, value in result.items():
            totals[key] = totals.get(key, 0) + value
        print(f"indexed batch: {result}")
        if not any(result.values()):
            break
    return totals


async def main() -> int:
    random.seed(20260629)
    await init_db()
    async with async_session_factory() as db:
        if args.reset_source:
            print("resetting previous massive seed data...")
            await reset_seed_data(db)

        source = (await db.execute(select(DataSource).where(DataSource.name == MARKER))).scalar_one_or_none()
        if not source:
            source = DataSource(
                name=MARKER,
                url="https://example.edu.cn/massive-vector-seed",
                scraper_type="static",
                frequency="manual",
                status="active",
            )
            db.add(source)
            await db.commit()
            await db.refresh(source)

        print(f"targets: {TARGETS}")
        await add_in_batches(db, [job_payload(i) for i in range(TARGETS["jobs"])], "jobs")
        await add_in_batches(db, [article_payload(i) for i in range(TARGETS["articles"])], "articles")
        await add_in_batches(db, [ods_payload(i, source.id) for i in range(TARGETS["ods"])], "ods")

        users = [user_payload(i) for i in range(TARGETS["users"])]
        await add_in_batches(db, users, "users")
        user_rows = (
            await db.execute(
                select(User)
                .where(User.email.like(f"massive_{RUN_ID}_%@example.test"))
                .order_by(User.id.desc())
                .limit(max(TARGETS["users"], 1))
            )
        ).scalars().all()
        user_ids = [user.id for user in user_rows] or [1]

        for idx, user in enumerate(user_rows, 1):
            await vector_store.upsert(db, "user", user.id, vector_store.user_profile_text(user), commit=False)
            if idx % args.batch == 0:
                await db.commit()
                print(f"vectorized users: {idx}/{len(user_rows)}")
        await db.commit()

        visible_counts = await seed_visible_user_activity(db, user_rows)
        print(f"seeded visible user activity: {visible_counts}")

        remaining_events = max(0, TARGETS["events"] - visible_counts["events"])
        events = [event_payload(i, user_ids[i % len(user_ids)]) for i in range(remaining_events)]
        if events:
            await add_in_batches(db, events, "additional events")

        persona_runs: list[dict] = []
        for _ in range(max(args.persona_loops, 0)):
            pending_seed_events = await db.scalar(
                select(func.count(UserEvent.id)).where(
                    UserEvent.user_id.in_(user_ids),
                    UserEvent.processed == False,  # noqa: E712
                )
            ) or 0
            if pending_seed_events == 0:
                break
            persona_result = await process_due_user_events(
                async_session_factory,
                limit_users=max(min(args.persona_users, len(user_rows)), 1),
            )
            persona_runs.append(persona_result)
            print(f"persona processing result: {persona_result}")

        indexed = await run_indexer(db)
        print(f"index totals: {indexed}")

        vector_total = await db.scalar(select(func.count(VectorRecord.id))) or 0
        chunk_total = await db.scalar(select(func.count(KnowledgeChunk.id))) or 0
        knowledge_vector_total = await db.scalar(select(func.count(KnowledgeVector.id))) or 0
        empty_vectors = await db.scalar(select(func.count(VectorRecord.id)).where(VectorRecord.dim <= 0)) or 0
        processed_visible_events = await db.scalar(
            select(func.count(UserEvent.id)).where(
                UserEvent.user_id.in_(user_ids),
                UserEvent.processed == True,  # noqa: E712
            )
        ) or 0
        pending_visible_events = await db.scalar(
            select(func.count(UserEvent.id)).where(
                UserEvent.user_id.in_(user_ids),
                UserEvent.processed == False,  # noqa: E712
            )
        ) or 0
        chat_messages = await db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.user_id.in_(user_ids))) or 0
        query_logs = await db.scalar(select(func.count(DataQueryLog.id)).where(DataQueryLog.user_id.in_(user_ids))) or 0

        kb_hits = await search_knowledge(db, "成都 数据分析 SQL Python 就业见习 补贴", top_k=5)
        job_hits = await vector_store.search(db, "job", "成都 数据分析 SQL Python", top_k=5)
        user_hits = await vector_store.search(db, "user", "成都 数据分析 SQL Python 应届生", top_k=5)

        checks = [
            ("vector_records created", vector_total >= TARGETS["jobs"] + TARGETS["articles"] + TARGETS["users"]),
            ("knowledge chunks created", chunk_total >= TARGETS["jobs"] + TARGETS["articles"]),
            ("knowledge vectors cover chunks", knowledge_vector_total == chunk_total),
            ("no empty vector records", empty_vectors == 0),
            ("business chat messages created", chat_messages >= visible_counts["messages"]),
            ("business query logs created", query_logs >= visible_counts["query_logs"]),
            ("persona processor verified", bool(persona_runs) and processed_visible_events > 0),
            ("knowledge search works", len(kb_hits) > 0),
            ("job vector search works", len(job_hits) > 0),
            ("user vector search works", len(user_hits) > 0),
        ]
        passed = 0
        for name, ok in checks:
            passed += int(ok)
            print(f"[{'PASS' if ok else 'FAIL'}] {name}")

        print("\nsummary:")
        print(f"- vector_records: {vector_total}")
        print(f"- knowledge_chunks: {chunk_total}")
        print(f"- knowledge_vectors: {knowledge_vector_total}")
        print(f"- empty_vector_records: {empty_vectors}")
        print(f"- visible_activity: {visible_counts}")
        print(f"- processed_visible_events: {processed_visible_events}")
        print(f"- pending_visible_events: {pending_visible_events}")
        print(f"- persona_runs: {persona_runs}")
        print(f"- chat_messages: {chat_messages}")
        print(f"- query_logs: {query_logs}")
        print(f"- knowledge_probe_titles: {[hit.get('title') for hit in kb_hits[:3]]}")
        print(f"- job_probe_hits: {job_hits[:3]}")
        print(f"- user_probe_hits: {user_hits[:3]}")
        print(f"\n==== {passed}/{len(checks)} checks passed ====")
        return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    finally:
        try:
            asyncio.run(close_db())
        except Exception:
            pass
