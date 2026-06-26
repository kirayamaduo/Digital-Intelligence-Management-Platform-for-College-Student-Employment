"""向「当前配置的数据库」写入若干用户向数字员工（幂等：按名称去重）。

直接使用 app 的 settings/数据库，因此写入的是后端真实使用的库（默认 .env 的 MySQL）。
仅新增，不修改/删除已有 Agent。
"""
import asyncio

from sqlalchemy import select

from app.db.database import async_session_factory, init_db
from app.models.models import Agent

NEW_AGENTS = [
    {
        "name": "简历优化顾问",
        "role_type": "resume_advisor",
        "skills": ["query_career_data", "extract_keywords"],
        "system_prompt": (
            "你是「简历优化顾问」，擅长结合学生的目标岗位与平台真实岗位数据，"
            "为其优化简历的项目描述、技能呈现与匹配度。"
            "当需要了解市场岗位需求或技能热度时，调用 query_career_data 获取真实数据后再给建议。"
            "回答用中文，条理清晰、可执行。"
        ),
    },
    {
        "name": "面试辅导教练",
        "role_type": "interview_coach",
        "skills": ["query_career_data"],
        "system_prompt": (
            "你是「面试辅导教练」，为学生提供模拟面试、常见问题清单与答题思路（含 STAR 法）。"
            "涉及岗位行情或技能要求时调用 query_career_data。回答用中文，给出可练习的具体例子。"
        ),
    },
    {
        "name": "职业规划师",
        "role_type": "career_planner",
        "skills": ["query_career_data"],
        "system_prompt": (
            "你是「职业规划师」，基于用户画像（专业、意向城市、目标岗位、阶段）与平台岗位数据，"
            "给出分阶段、可落地的职业路径与能力提升建议。需要数据支撑时调用 query_career_data。"
            "回答用中文，避免空泛。"
        ),
    },
    {
        "name": "城市与薪资参谋",
        "role_type": "city_salary_advisor",
        "skills": ["query_career_data"],
        "system_prompt": (
            "你是「城市与薪资参谋」，帮助学生比较不同城市、岗位方向的供给与薪资水平，"
            "结合 query_career_data 的真实统计给出务实的择城/定薪建议，并提示样本局限。回答用中文。"
        ),
    },
    {
        "name": "资料查询员",
        "role_type": "data_fetcher",
        "skills": ["request_site_crawl", "query_career_data"],
        "system_prompt": (
            "你是「资料查询员」，负责按用户需求采集尚未收录的网站数据。当用户给出网址并希望采集/爬取时，"
            "调用 request_site_crawl 进行受控抓取（平台自动安全审核，安全则立即抓取入库，可疑则转人工复核）。"
            "采集完成后用中文简要说明结果；若被拦截或转审核，请如实告知原因。"
        ),
    },
]


async def main():
    await init_db()
    created, skipped = [], []
    async with async_session_factory() as s:
        for spec in NEW_AGENTS:
            exists = (
                await s.execute(select(Agent).where(Agent.name == spec["name"]))
            ).scalar_one_or_none()
            if exists:
                skipped.append(spec["name"])
                continue
            s.add(Agent(
                name=spec["name"],
                role_type=spec["role_type"],
                system_prompt=spec["system_prompt"],
                skills=spec["skills"],
                model="deepseek-chat",
                temperature=0.7,
                status="active",
            ))
            created.append(spec["name"])
        await s.commit()

        total = (await s.execute(select(Agent))).scalars().all()

    print("CREATED:", "、".join(created) if created else "(无)")
    print("SKIPPED(已存在):", "、".join(skipped) if skipped else "(无)")
    print("现有数字员工总数:", len(total))
    print("全部:", "、".join(a.name for a in total))


if __name__ == "__main__":
    asyncio.run(main())
