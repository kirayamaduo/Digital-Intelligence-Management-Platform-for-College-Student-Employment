"""演示用增量种子数据 —— 让「人才洞察」看板（求职漏斗 / 技能供需 / 投递管线）有真实观感。

区别于 seed.py（平台启动默认配置）：本脚本只补充「演示态业务数据」，且**幂等 + 安全**：
- 只给内置示例学生（zhangsan/lisi/... 与 demo_* 学生）补技能、简历、投递、面试；
- 绝不修改真实注册用户（不会 UPDATE 非示例用户，不删除任何数据）；
- 重复运行不会产生重复记录（靠唯一约束 / 存在性检查）。

用法：
    cd backend && python seed_demo.py            # 注入演示数据
    cd backend && python seed_demo.py --reset     # 先清掉本脚本注入的演示数据再重建
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3

NOW = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
TODAY = datetime.date.today().strftime("%Y-%m-%d")

# 内置示例学生（seed.py 已创建）→ 若技能为空则补齐，使技能供给/覆盖率有数据
SEED_STUDENT_SKILLS: dict[str, list[str]] = {
    "zhangsan": ["Java", "Spring", "MySQL", "Redis", "微服务"],
    "lisi": ["C语言", "嵌入式", "Linux", "STM32"],
    "wangwu": ["产品设计", "Axure", "数据分析", "办公软件"],
    "zhaoliu": ["Python", "数据分析", "SQL", "机器学习", "Pandas"],
    "sunqi": ["运营", "新媒体", "文案写作", "英语"],
}

# 额外演示学生（username 以 demo_ 前缀，便于识别 / 清理）
DEMO_STUDENTS: list[dict] = [
    {"username": "demo_qianwei", "nickname": "钱蔚", "major": "计算机科学与技术",
     "city": "成都", "position": "前端开发工程师", "stage": "应届生",
     "skills": ["Vue", "TypeScript", "JavaScript", "CSS", "Webpack"]},
    {"username": "demo_zhoujie", "nickname": "周杰", "major": "软件工程",
     "city": "杭州", "position": "Java后端", "stage": "应届生",
     "skills": ["Java", "Spring", "MySQL", "Kafka"]},
    {"username": "demo_wuxin", "nickname": "吴欣", "major": "数据科学与大数据",
     "city": "北京", "position": "数据分析师", "stage": "应届生",
     "skills": ["Python", "SQL", "数据可视化", "数据分析"]},
    {"username": "demo_zhengkai", "nickname": "郑凯", "major": "人工智能",
     "city": "上海", "position": "算法工程师", "stage": "研一",
     "skills": ["Python", "深度学习", "PyTorch", "机器学习"]},
    {"username": "demo_fenglin", "nickname": "冯琳", "major": "网络工程",
     "city": "成都", "position": "运维开发", "stage": "应届生",
     "skills": ["Linux", "Docker", "Kubernetes", "DevOps"]},
    {"username": "demo_hanmei", "nickname": "韩梅", "major": "视觉传达设计",
     "city": "深圳", "position": "UI设计师", "stage": "大四",
     "skills": ["UI设计", "Figma", "Photoshop"]},
    {"username": "demo_xudong", "nickname": "许东", "major": "电子信息工程",
     "city": "绵阳", "position": "嵌入式开发", "stage": "大四",
     "skills": ["C语言", "C++", "嵌入式", "电路设计"]},
    {"username": "demo_yangfan", "nickname": "杨帆", "major": "市场营销",
     "city": "重庆", "position": "电商运营", "stage": "应届生",
     "skills": ["电商运营", "数据运营", "新媒体", "办公软件"]},
    {"username": "demo_luyao", "nickname": "陆瑶", "major": "统计学",
     "city": "成都", "position": "数据分析师", "stage": "应届生",
     "skills": ["数据分析", "统计分析", "SQL", "Python"]},
    {"username": "demo_shenbo", "nickname": "沈波", "major": "信息安全",
     "city": "北京", "position": "安全工程师", "stage": "研一",
     "skills": ["网络安全", "Python", "Linux"]},
]

# 额外演示岗位（丰富技能需求分布；INSERT OR IGNORE 幂等）
DEMO_JOBS: list[tuple] = [
    ("前端开发工程师", "阿里巴巴", 16.0, 28.0, "杭州", "本科", "1-3年", "前端",
     ["Vue", "React", "TypeScript", "Webpack"]),
    ("Java开发工程师", "京东", 18.0, 32.0, "北京", "本科", "3-5年", "后端",
     ["Java", "Spring", "MySQL", "Redis", "微服务"]),
    ("算法工程师(NLP)", "百度", 25.0, 45.0, "北京", "硕士", "1-3年", "算法",
     ["Python", "深度学习", "自然语言处理", "PyTorch", "大模型"]),
    ("数据分析师", "字节跳动", 18.0, 30.0, "上海", "本科", "1-3年", "数据",
     ["SQL", "Python", "数据分析", "数据可视化"]),
    ("大数据开发工程师", "华为", 20.0, 35.0, "成都", "本科", "3-5年", "数据",
     ["Spark", "Java", "ETL", "数据仓库"]),
    ("运维开发工程师", "腾讯", 18.0, 30.0, "深圳", "本科", "3-5年", "运维",
     ["Linux", "Docker", "Kubernetes", "DevOps", "监控告警"]),
    ("UI设计师", "小米", 12.0, 22.0, "北京", "本科", "1-3年", "设计",
     ["UI设计", "Figma", "Photoshop"]),
    ("嵌入式软件工程师", "大疆", 15.0, 28.0, "深圳", "本科", "1-3年", "嵌入式",
     ["C语言", "C++", "嵌入式", "Linux"]),
    ("安全工程师", "奇安信", 16.0, 30.0, "北京", "本科", "1-3年", "安全",
     ["网络安全", "Python", "Linux"]),
    ("电商运营专员", "拼多多", 10.0, 18.0, "上海", "本科", "1-3年", "运营",
     ["电商运营", "数据运营", "新媒体"]),
]

# 投递状态分布（用于漏斗 & 管线；覆盖各阶段，含 offer/未通过）
_STATUSES = ["saved", "applied", "applied", "written_test", "interview", "offer", "rejected"]


def _db_path() -> str:
    url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./career_platform.db")
    # 提取 sqlite 文件路径
    path = url.split("///")[-1] if "///" in url else "career_platform.db"
    if not os.path.isabs(path):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
    return path


def _ensure_user(
    cur,
    username,
    nickname,
    major,
    city,
    position,
    stage,
    skills,
    password_hash,
) -> int:
    row = cur.execute("SELECT id, skills FROM users WHERE username=?", (username,)).fetchone()
    skills_json = json.dumps(skills, ensure_ascii=False)
    if row:
        uid, cur_skills = row
        # 只在技能为空时补齐，避免覆盖真实数据
        if not cur_skills or cur_skills in ("[]", "null"):
            cur.execute("UPDATE users SET skills=? WHERE id=?", (skills_json, uid))
        return uid
    cur.execute(
        "INSERT INTO users (username,email,hashed_password,nickname,role,major,target_city,"
        "target_position,current_stage,skills,status,is_verified,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (username, f"{username}@demo.careerplan.local", password_hash, nickname, "USER",
         major, city, position, stage, skills_json, "ACTIVE", 1, NOW, NOW),
    )
    return cur.lastrowid


def _ensure_jobs(cur) -> None:
    for title, company, smin, smax, city, edu, exp, cat, skills in DEMO_JOBS:
        exists = cur.execute(
            "SELECT id FROM dwd_job_posts WHERE title=? AND company=?", (title, company)
        ).fetchone()
        if exists:
            continue
        desc = json.dumps({"skills": skills}, ensure_ascii=False)
        cur.execute(
            "INSERT INTO dwd_job_posts (title,company,salary_min,salary_max,city,education,"
            "experience,category,description,source,source_url,publish_date,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (title, company, smin, smax, city, edu, exp, cat, desc,
             "seed_demo", "https://careerplan.com/demo", TODAY, NOW),
        )


def _ensure_resume(cur, uid, name, position, city, skills) -> None:
    exists = cur.execute("SELECT id FROM resumes WHERE user_id=?", (uid,)).fetchone()
    if exists:
        return
    content = json.dumps({"basics": {"name": name, "headline": position}}, ensure_ascii=False)
    cur.execute(
        "INSERT INTO resumes (user_id,title,real_name,intended_position,intended_city,"
        "skill_text,content,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (uid, f"{name}-{position}", name, position, city,
         "、".join(skills), content, NOW, NOW),
    )


def _ensure_application(cur, uid, job_id, status) -> None:
    exists = cur.execute(
        "SELECT id FROM job_applications WHERE user_id=? AND job_id=?", (uid, job_id)
    ).fetchone()
    if exists:
        return
    timeline = json.dumps([{"status": status, "note": "演示数据", "at": NOW}], ensure_ascii=False)
    cur.execute(
        "INSERT INTO job_applications (user_id,job_id,status,notes,timeline,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (uid, job_id, status, "演示投递记录", timeline, NOW, NOW),
    )


def _ensure_interview(cur, uid, position) -> None:
    exists = cur.execute(
        "SELECT id FROM interview_sessions WHERE user_id=? AND target_position=?", (uid, position)
    ).fetchone()
    if exists:
        return
    panel = json.dumps([
        {"role": "hr", "interviewer": "HR 面试官", "focus": "综合素质"},
        {"role": "tech", "interviewer": "技术面试官", "focus": position},
    ], ensure_ascii=False)
    cur.execute(
        "INSERT INTO interview_sessions (user_id,target_position,status,panel,transcript,"
        "turn_index,total_turns,overall_score,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (uid, position, "finished", panel, "[]", 6, 6, 78, NOW, NOW),
    )


def _reset(cur) -> None:
    """清理本脚本注入的演示数据（不动真实数据）。"""
    demo_ids = [r[0] for r in cur.execute(
        "SELECT id FROM users WHERE username LIKE 'demo\\_%' ESCAPE '\\'"
    ).fetchall()]
    seed_ids = [r[0] for r in cur.execute(
        "SELECT id FROM users WHERE username IN (%s)" % ",".join("?" * len(SEED_STUDENT_SKILLS)),
        tuple(SEED_STUDENT_SKILLS.keys()),
    ).fetchall()]
    all_ids = demo_ids + seed_ids
    if all_ids:
        qmarks = ",".join("?" * len(all_ids))
        cur.execute(f"DELETE FROM job_applications WHERE user_id IN ({qmarks})", all_ids)
        cur.execute(f"DELETE FROM interview_sessions WHERE user_id IN ({qmarks})", all_ids)
        # 简历/技能：只清 demo_ 学生（示例学生的简历可能被手动编辑过，保守起见只删 demo_）
        if demo_ids:
            dq = ",".join("?" * len(demo_ids))
            cur.execute(f"DELETE FROM resumes WHERE user_id IN ({dq})", demo_ids)
    cur.execute("DELETE FROM dwd_job_posts WHERE source='seed_demo'")
    cur.execute("DELETE FROM users WHERE username LIKE 'demo\\_%' ESCAPE '\\'")
    print(f"  🧹 已清理演示数据：demo 学生 {len(demo_ids)} 名 + 演示岗位")


def main(reset: bool = False) -> None:
    path = _db_path()
    if not os.path.exists(path):
        raise SystemExit(f"❌ 数据库不存在：{path}\n   请先运行 python seed.py 初始化。")
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    print(f"📀 数据库：{path}")

    if reset:
        _reset(cur)
        conn.commit()
        conn.close()
        print("✅ 演示数据已重置")
        return

    from app.core.config import settings
    from app.core.security import hash_password

    demo_password = settings.SEED_DEMO_PASSWORD or ""
    if len(demo_password) < 12:
        raise SystemExit(
            "❌ 演示 seed 已安全关闭：请显式设置至少 12 位的 "
            "SEED_DEMO_PASSWORD"
        )
    demo_password_hash = hash_password(demo_password)

    _ensure_jobs(cur)

    # 收集所有学生（内置 + demo_）
    students: list[dict] = []
    for uname, skills in SEED_STUDENT_SKILLS.items():
        row = cur.execute(
            "SELECT id, nickname, target_position, target_city FROM users WHERE username=?", (uname,)
        ).fetchone()
        if not row:
            continue
        uid = _ensure_user(
            cur,
            uname,
            row[1] or uname,
            "",
            row[3] or "成都",
            row[2] or "",
            "",
            skills,
            demo_password_hash,
        )
        students.append({"id": uid, "name": row[1] or uname,
                         "position": row[2] or "求职", "city": row[3] or "成都", "skills": skills})

    for s in DEMO_STUDENTS:
        uid = _ensure_user(
            cur,
            s["username"],
            s["nickname"],
            s["major"],
            s["city"],
            s["position"],
            s["stage"],
            s["skills"],
            demo_password_hash,
        )
        students.append({"id": uid, "name": s["nickname"], "position": s["position"],
                        "city": s["city"], "skills": s["skills"]})

    job_ids = [r[0] for r in cur.execute(
        "SELECT id FROM dwd_job_posts ORDER BY id"
    ).fetchall()]
    if not job_ids:
        print("  ⚠️ 岗位库为空，跳过投递/面试注入")
    else:
        # 漏斗分布：全部学生画像完整；~80% 简历；~65% 投递；~40% 面试；含 offer/未通过
        n = len(students)
        for i, s in enumerate(students):
            if i < int(n * 0.8):
                _ensure_resume(cur, s["id"], s["name"], s["position"], s["city"], s["skills"])
            if i < int(n * 0.67):
                # 每人投递 2~3 个岗位，状态按分布轮转
                for k in range(2 + (i % 2)):
                    jid = job_ids[(i * 3 + k) % len(job_ids)]
                    status = _STATUSES[(i + k) % len(_STATUSES)]
                    _ensure_application(cur, s["id"], jid, status)
            if i < int(n * 0.4):
                _ensure_interview(cur, s["id"], s["position"])

    conn.commit()

    # 汇总
    tot = cur.execute("SELECT COUNT(*) FROM users WHERE role='USER'").fetchone()[0]
    res = cur.execute("SELECT COUNT(DISTINCT user_id) FROM resumes").fetchone()[0]
    app = cur.execute("SELECT COUNT(*) FROM job_applications").fetchone()[0]
    off = cur.execute("SELECT COUNT(*) FROM job_applications WHERE status='offer'").fetchone()[0]
    itv = cur.execute("SELECT COUNT(DISTINCT user_id) FROM interview_sessions").fetchone()[0]
    job = cur.execute("SELECT COUNT(*) FROM dwd_job_posts").fetchone()[0]
    conn.close()
    print("✅ 演示数据注入完成")
    print(f"   学生总数 {tot} · 有简历 {res} · 投递记录 {app}（Offer {off}） · 参加面试 {itv} · 岗位 {job}")
    print("   演示学生密码来自 SEED_DEMO_PASSWORD，脚本不会回显")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="演示用增量种子数据")
    parser.add_argument("--reset", action="store_true", help="清理本脚本注入的演示数据")
    args = parser.parse_args()
    main(reset=args.reset)
