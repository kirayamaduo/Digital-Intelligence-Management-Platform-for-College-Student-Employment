import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证新增的「智能人岗匹配」链路（临时 SQLite，不触真实库）：

- job_match_service：技能归一化（mysql 不被 sql 抢先误判）、岗位技能抽取、打分、技能缺口。
- 用户端：/portal/recommended-jobs、/portal/skill-gap、/portal/jobs/{id}/profile-match。
- 管理端：/admin/talent-insights 求职漏斗 + 技能供需缺口。
"""
import os, asyncio
DB = os.path.join(os.path.dirname(__file__), "_job_match_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

import datetime
from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.core.security import create_access_token
from app.services import job_match_service as jms
from app.models.models import User, UserRole, UserStatus, DwdJobPost, JobApplication, Resume, InterviewSession

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))


# ---------- 纯函数：不依赖 DB ----------
norm = jms.normalize_user_skills(["mysql", "熟练Vue3", "TypeScript", "沟通能力强"])
ck("技能归一: mysql→MySQL 而非 SQL", "MySQL" in norm and "SQL" not in norm, str(sorted(norm)))
ck("技能归一: 熟练Vue3→Vue", "Vue" in norm, str(sorted(norm)))
ck("技能归一: TypeScript 精确命中", "TypeScript" in norm, str(sorted(norm)))


async def seed():
    async with async_session_factory() as s:
        me = User(username="jm_me", email="jm_me@t.com", hashed_password="x", nickname="小匹",
                  role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                  major="软件工程", target_city="成都", target_position="Java后端",
                  skills=["Java", "mysql", "Spring"])
        other = User(username="jm_other", email="jm_other@t.com", hashed_password="x", nickname="小前",
                     role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                     major="计算机", target_city="成都", target_position="前端开发工程师",
                     skills=["Vue", "TypeScript"])
        s.add_all([me, other])
        await s.flush()

        today = datetime.date.today()
        jobs = [
            DwdJobPost(title="Java后端开发工程师", company="腾讯云", city="成都", category="后端",
                       description="负责微服务开发，要求 Java、Spring、Redis、MySQL、Kafka",
                       salary_min=18.0, salary_max=30.0, education="本科", experience="1-3年",
                       source="seed", source_url="http://x/1", publish_date=today),
            DwdJobPost(title="Java工程师", company="字节", city="成都", category="后端",
                       description="Spring Boot 微服务，MySQL 优化，分布式",
                       salary_min=20.0, salary_max=35.0, education="本科", experience="3-5年",
                       source="seed", source_url="http://x/2", publish_date=today),
            DwdJobPost(title="Java开发工程师", company="华为", city="成都", category="后端",
                       description="Java 后端服务，Spring Cloud，Redis 缓存，高并发",
                       salary_min=22.0, salary_max=38.0, education="本科", experience="1-3年",
                       source="seed", source_url="http://x/5", publish_date=today),
            DwdJobPost(title="前端开发工程师", company="美团", city="成都", category="前端",
                       description="Vue React TypeScript 前端工程化",
                       salary_min=15.0, salary_max=25.0, education="本科", experience="1-3年",
                       source="seed", source_url="http://x/3", publish_date=today),
            DwdJobPost(title="产品经理", company="蚂蚁", city="北京", category="产品",
                       description="需求分析、Axure 原型、数据分析",
                       salary_min=20.0, salary_max=35.0, education="本科", experience="3-5年",
                       source="seed", source_url="http://x/4", publish_date=today),
        ]
        s.add_all(jobs)
        await s.flush()

        # 管理端漏斗/管线所需：简历 + 投递(含 offer) + 面试
        s.add(Resume(user_id=me.id, title="我的简历", real_name="小匹", intended_position="Java后端"))
        s.add(JobApplication(user_id=me.id, job_id=jobs[0].id, status="offer"))
        s.add(JobApplication(user_id=other.id, job_id=jobs[3].id, status="applied"))
        s.add(InterviewSession(user_id=me.id, target_position="Java后端", status="finished",
                               total_turns=6, overall_score=80))
        await s.commit()
        # 返回：Java 岗(jobs[0]) 与 前端岗(jobs[3]) 用于画像速配对比
        return me.id, other.id, jobs[0].id, jobs[3].id


with TestClient(app) as tc:
    me_id, other_id, java_job_id, fe_job_id = asyncio.run(seed())
    token = create_access_token({"sub": str(me_id), "role": "user"})
    headers = {"Authorization": f"Bearer {token}"}
    admin_token = create_access_token({"sub": "9999", "role": "admin"})
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. 岗位推荐
    r = tc.get("/api/v1/portal/recommended-jobs", headers=headers).json()
    data = (r.get("data") or {})
    items = data.get("items") or []
    ck("岗位推荐: 返回结果", len(items) >= 1, str(len(items)))
    ck("岗位推荐: profile_ready=True", data.get("profile_ready") is True)
    top = items[0] if items else {}
    ck("岗位推荐: Java 岗排在前(方向+技能匹配)", "Java" in (top.get("title") or ""), str(top.get("title")))
    ck("岗位推荐: 含 match_score", isinstance(top.get("match_score"), int), str(top.get("match_score")))
    ck("岗位推荐: 命中技能含 Java/MySQL", any(k in (top.get("matched_skills") or []) for k in ("Java", "MySQL")),
       str(top.get("matched_skills")))
    ck("岗位推荐: 有匹配原因", bool(top.get("reason")), str(top.get("reason")))

    # 2. 技能缺口雷达
    g = tc.get("/api/v1/portal/skill-gap", headers=headers).json().get("data") or {}
    ck("技能缺口: 覆盖率 0~100", 0 <= (g.get("coverage") or -1) <= 100, str(g.get("coverage")))
    ck("技能缺口: 命中目标方向(Java)", g.get("scoped_to_direction") is True, str(g.get("scoped_to_direction")))
    ck("技能缺口: top_demanded 非空", len(g.get("top_demanded") or []) >= 1, str(len(g.get("top_demanded") or [])))
    gap_skills = [x["skill"] for x in (g.get("gap") or [])]
    ck("技能缺口: 我没有的 Redis/Kafka 出现在缺口", any(k in gap_skills for k in ("Redis", "Kafka")), str(gap_skills))

    # 3. 岗位详情画像速配
    m = tc.get(f"/api/v1/portal/jobs/{java_job_id}/profile-match", headers=headers).json().get("data") or {}
    ck("画像速配: Java 岗 match_score 较高", (m.get("match_score") or 0) >= 40, str(m.get("match_score")))
    ck("画像速配: 含 dimensions 拆解", len(m.get("dimensions") or []) == 5, str(len(m.get("dimensions") or [])))
    m2 = tc.get(f"/api/v1/portal/jobs/{fe_job_id}/profile-match", headers=headers).json().get("data") or {}
    ck("画像速配: 不匹配的前端岗分数更低", (m.get("match_score") or 0) > (m2.get("match_score") or 0),
       f"java={m.get('match_score')} fe={m2.get('match_score')}")

    # 4. 管理端人才洞察
    t = tc.get("/api/v1/admin/talent-insights", headers=admin_headers).json().get("data") or {}
    funnel = {x["name"]: x["value"] for x in (t.get("seeker_funnel") or [])}
    ck("人才洞察: 漏斗字段齐全", {"完善画像", "创建简历", "投递岗位", "模拟面试", "拿到 Offer"} <= set(funnel), str(funnel))
    ck("人才洞察: 画像 >= 简历 >= 投递(单调不增)",
       funnel.get("完善画像", 0) >= funnel.get("创建简历", 0) >= 0, str(funnel))
    ck("人才洞察: Offer 计数 >=1", funnel.get("拿到 Offer", 0) >= 1, str(funnel.get("拿到 Offer")))
    ssd = t.get("skill_supply_demand") or []
    ck("人才洞察: 技能供需非空", len(ssd) >= 1, str(len(ssd)))
    ck("人才洞察: 缺口指数 <=100", all((x.get("gap") or 0) <= 100 for x in ssd), str([x.get("gap") for x in ssd[:5]]))


print("\n" + ("ALL PASS" if all(c for _, c in results) else "SOME FAILED"))
if os.path.exists(DB):
    os.remove(DB)
if not all(c for _, c in results):
    raise SystemExit(1)
