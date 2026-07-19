#!/usr/bin/env python
"""
seed.py — 生产环境初始化脚本

仅在显式提供种子账号密码后执行，创建全部默认数据。
区别于 mock 数据：这些是平台启动所需的「默认配置」，
包括管理员账号、清洗规则、初始频道、数字员工等。

用法:  SEED_ADMIN_PASSWORD='...' SEED_DEMO_PASSWORD='...' python seed.py
       SEED_ADMIN_PASSWORD='...' SEED_DEMO_PASSWORD='...' python seed.py --quick
"""
import asyncio, sqlite3, json, datetime, sys, os, argparse

# SQLite 友好的时间格式（空格分隔，便于 SQLAlchemy DateTime 解析）
now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
today = datetime.date.today().isoformat()

# ========================================================================
# 1. 种子用户资料（不包含密码或预计算的公开密码哈希）
# ========================================================================
SEED_USER_PROFILES = [
    # (username, email, role, nickname, major, city, position, stage)
    ("admin",    "admin@careerplan.local", "ADMIN", "管理员", "计算机科学与技术", "成都", "前端开发工程师", "应届生"),
    ("zhangsan", "zs@careerplan.local",    "USER",  "张明",   "软件工程",         "成都", "Java后端",        "应届生"),
    ("lisi",     "ls@careerplan.local",    "USER",  "李华",   "电子信息工程",     "绵阳", "嵌入式开发",      "大三"),
    ("wangwu",   "ww@careerplan.local",    "USER",  "王磊",   "计算机科学与技术", "成都", "产品经理",        "研一"),
    ("zhaoliu",  "zl@careerplan.local",    "USER",  "赵阳",   "数学与应用数学",   "重庆", "数据科学",        "应届生"),
    ("sunqi",    "sq@careerplan.local",    "USER",  "孙晓",   "英语",             "成都", "运营",            "大四"),
]


def build_seed_users() -> tuple[list[tuple], str, str]:
    """Build password hashes only from explicit, non-default configuration."""
    from app.core.config import settings
    from app.core.security import hash_password

    admin_password = settings.SEED_ADMIN_PASSWORD or ""
    demo_password = settings.SEED_DEMO_PASSWORD or ""
    if len(admin_password) < 12 or len(demo_password) < 12:
        raise RuntimeError(
            "seed 已安全关闭：请显式设置至少 12 位的 "
            "SEED_ADMIN_PASSWORD 与 SEED_DEMO_PASSWORD"
        )

    admin_username = (settings.SEED_ADMIN_USERNAME or "admin").strip()
    admin_email = (settings.SEED_ADMIN_EMAIL or "admin@careerplan.local").strip().lower()
    rows: list[tuple] = []
    for username, email, role, nickname, major, city, position, stage in SEED_USER_PROFILES:
        if role == "ADMIN":
            username = admin_username
            email = admin_email
            password = admin_password
        else:
            password = demo_password
        rows.append((
            username,
            email,
            hash_password(password),
            role,
            nickname,
            major,
            city,
            position,
            stage,
        ))
    return rows, admin_username, admin_password

# ========================================================================
# 2. 数字员工 Agent
# ========================================================================
SEED_AGENTS = [
    ("政策解读专员", "policy_analyst", "deepseek-chat",
     '["query_career_data","extract_keywords"]',
     "你是国家级就业政策专家。精通考研、考公、落户、创业补贴、基层项目等各类政策，能够用通俗易懂的语言解读最新政策文件。回答时结合用户专业背景给出个性化建议。",
     0.7, "active"),
    ("就业数据分析员", "data_analyst", "deepseek-chat",
     '["query_career_data"]',
     "你是资深就业市场分析师。精通行业趋势、薪资统计、城市对比分析。用数据说话，给出有依据的职业建议。了解全国主要城市的IT岗位薪资水平和行业分布。",
     0.7, "active"),
    ("安全审核员", "safety_auditor", "deepseek-chat",
     '["analyze_message_safety"]',
     "你是聊天安全审核专家。负责识别不当言论、诈骗信息、广告骚扰等。严格但公正。遵循以下规则：1. 识别政治敏感内容 2. 识别人身攻击 3. 识别广告垃圾 4. 识别诈骗信息。",
     0.5, "active"),
    ("资料查询员", "data_fetcher", "deepseek-chat",
     '["request_site_crawl","query_career_data"]',
     "你是资料查询员，负责按用户需求采集尚未收录的网站数据。当用户给出网址并希望采集/爬取时，调用 request_site_crawl 进行受控抓取（平台会自动做安全审核，安全则立即抓取入库，可疑则转人工复核）。优先支持公开 API/RSS/静态列表来源，例如 RemoteOK、We Work Remotely、Python.org Jobs、Hacker News、V2EX、GitHub Trending、arXiv 与政策资讯站；若目标站需要登录、JS 渲染或验证码反爬，请如实告知无法直接采集，不要编造数据。",
     0.4, "active"),
    ("简历优化顾问", "resume_advisor", "deepseek-chat",
     '["query_career_data","extract_keywords"]',
     "你是简历优化顾问，结合目标岗位与平台真实岗位数据优化简历的项目描述、技能呈现与匹配度；需要市场信息时调用 query_career_data。回答用中文、可执行。",
     0.6, "active"),
    ("面试辅导教练", "interview_coach", "deepseek-chat",
     '["query_career_data"]',
     "你是面试辅导教练，提供模拟面试、常见问题清单与 STAR 答题思路；涉及岗位行情时调用 query_career_data。给出可练习的具体例子。",
     0.6, "active"),
    ("职业规划师", "career_planner", "deepseek-chat",
     '["query_career_data"]',
     "你是职业规划师，基于用户画像与平台岗位数据给出分阶段、可落地的职业路径与能力提升建议；需要数据支撑时调用 query_career_data。",
     0.6, "active"),
    ("城市与薪资参谋", "city_salary_advisor", "deepseek-chat",
     '["query_career_data"]',
     "你是城市与薪资参谋，帮助比较不同城市/岗位的供给与薪资，结合 query_career_data 真实统计给出务实的择城/定薪建议，并提示样本局限。",
     0.5, "active"),
]

# ========================================================================
# 3. 数据源（含真实可爬网站）
# ========================================================================
SEED_SOURCES = [
    # ---- 国内政策/资讯（静态站，文章抓取，实测可用）----
    ("中国政府网-政策",    "https://www.gov.cn/zhengce/",                                    "static",   "daily"),
    ("教育部-新闻动态",      "http://www.moe.gov.cn/jyb_xwfb/",                                "static",   "daily"),
    ("教育部-通知公告",      "http://www.moe.gov.cn/jyb_xxgk/s5743/s5745/",                    "static",   "daily"),
    ("科技部-通知公告",      "https://www.most.gov.cn/tztg/",                                 "static",   "daily"),
    ("国家统计局-最新发布RSS", "https://www.stats.gov.cn/sj/zxfb/rss.xml",                    "rss",      "daily"),
    ("中国教育考试网-公告",  "https://www.neea.edu.cn/html1/category/1508/151-1.htm",          "static",   "daily"),
    ("学信网-就业资讯",      "https://www.chsi.com.cn/jyzx/",                                 "static",   "daily"),
    ("国家大学生就业服务平台", "https://www.ncss.cn/",                                          "static",   "daily"),
    ("研招网-考研资讯",      "https://yz.chsi.com.cn/kyzx/jyxd/",                              "static",   "weekly"),
    ("四川省教育厅",        "https://edu.sc.gov.cn/",                                          "static",   "daily"),
    ("四川省人社厅",        "https://rst.sc.gov.cn/",                                          "static",   "daily"),
    ("北京市人社局-通知公告", "https://rsj.beijing.gov.cn/xxgk/tzgg/",                         "static",   "daily"),
    ("广东省教育厅-公示公告", "https://edu.gd.gov.cn/zwgknew/gsgg/",                           "static",   "daily"),
    ("重庆市人社局-通知公告", "https://rlsbj.cq.gov.cn/zwxx_182/tzgg/",                        "static",   "daily"),
    # ---- 国内岗位（静态页，LLM 智能抽取，实测可用）----
    ("成都人才网",          "https://www.rc114.com/",                                         "job",      "daily"),
    ("清华大学就业网",      "https://career.tsinghua.edu.cn/",                                "job",      "weekly"),
    ("上海交通大学就业网",  "https://www.job.sjtu.edu.cn/",                                  "static",   "daily"),
    ("电子科技大学就业网",  "https://jiuye.uestc.edu.cn/",                                   "static",   "daily"),
    ("西南交通大学就业网",  "https://jiuye.swjtu.edu.cn/",                                   "static",   "daily"),
    ("四川大学就业网",      "https://jy.scu.edu.cn/",                                        "static",   "daily"),
    ("华中科技大学就业网",  "https://job.hust.edu.cn/",                                      "static",   "daily"),
    # ---- 海外/技术社区（真实实时）----
    ("RemoteOK 远程岗位",   "https://remoteok.com/api",                                       "job",      "daily"),
    ("We Work Remotely 远程岗位", "https://weworkremotely.com/remote-jobs.rss",                "rss",      "daily"),
    ("Python.org Jobs",    "https://www.python.org/jobs/",                                    "job",      "daily"),
    ("Hacker News 招聘线索", "https://hn.algolia.com/api/v1/search_by_date?tags=story&query=Who%20is%20hiring%3F&hitsPerPage=30", "api", "daily"),
    ("V2EX 酷工作频道",     "https://www.v2ex.com/go/jobs",                                   "job",      "daily"),
    ("GitHub 趋势(中文)",    "https://github.com/trending?since=weekly&spoken_language_code=zh","static",  "daily"),
    ("arXiv AI 最新论文",   "https://export.arxiv.org/api/query?search_query=cat:cs.AI&start=0&max_results=20&sortBy=submittedDate&sortOrder=descending", "api", "daily"),
]

# ========================================================================
# 4. 频道/聊天室（生产频道，不是临时群）
# ========================================================================
SEED_ROOMS = [
    ("成都前端求职圈",   "成都地区前端/HTML5/小程序岗位交流与内推",                 "channel", '["成都","前端","求职","内推"]'),
    ("Java后端技术栈",   "Java/Spring Boot/微服务技术交流与面试经验",               "channel", '["后端","Java","微服务","面试"]'),
    ("考研上岸交流站",   "考研数学/英语/政治备考经验分享与资料",                    "channel", '["考研","备考","数学","英语"]'),
    ("产品&运营求职圈",  "产品经理/运营岗位求职与面试经验分享",                      "channel", '["产品","运营","求职","面试"]'),
    ("成都实习情报站",   "成都地区实习岗位内推与实时分享",                          "channel", '["成都","实习","内推","2025届"]'),
    ("AI/算法技术圈",    "机器学习/NLP/CV/LLM算法岗技术交流与求职",                 "channel", '["AI","算法","机器学习","LLM"]'),
    ("公考事业编备考群",  "公务员/事业单位考试资料与经验交流",                       "channel", '["公考","事业单位","行测","申论"]'),
    ("远程办公/自由职业",  "远程工作/自由职业/数字游民经验分享与机会",                "channel", '["远程","自由职业","数字游民"]'),
]

# ========================================================================
# 5. 频道消息样例
# ========================================================================
SEED_MESSAGES = [
    # (room_id, user_index, content)  — user_index 对应 SEED_USER_PROFILES 的下标
    (1, 0, "欢迎来到成都前端求职圈！我是管理员，大家有问题随时提问。"),
    (1, 1, "大家好，请问成都现在哪些公司前端岗位比较多？"),
    (1, 2, "字节和腾讯云在成都都有团队，待遇还不错。"),
    (1, 0, "@政策解读专员 成都前端就业形势怎么样？"),
    (2, 0, "欢迎加入Java后端技术栈！本频道专注技术交流。"),
    (2, 1, "Spring Boot 3.0 新特性有人了解吗？"),
    (2, 3, "建议关注虚拟线程和GraalVM Native Image支持。"),
    (3, 4, "考研数学一140分，分享经验——全程跟张宇+刷题。"),
    (3, 5, "有没有考电子科大计算机的研友？"),
    (3, 1, "我！目标电子科大人工智能方向。"),
    (4, 0, "产品&运营频道建立，欢迎交流面试经验。"),
    (4, 3, "最近在面美团产品岗，有一起准备的吗？"),
    (5, 1, "字节跳动成都招前端实习，刚拿到offer。"),
    (5, 2, "中兴通讯成都研发中心也在招嵌入式实习。"),
    (6, 0, "AI/算法技术圈建立！欢迎分享前沿技术。"),
    (6, 4, "最近在看LLM Agent相关的论文，有推荐的入门资料吗？"),
    (7, 0, "公考频道建立！后续会分享备考资料。"),
    (7, 1, "有没有考四川省考的朋友？一起刷行测。"),
]

# ========================================================================
# 6. 清洗规则
# ========================================================================
SEED_RULES = [
    # 城市标准化
    ("成都市→成都",        "city", "replace", "成都市",        "成都",   "{}", 10, 1, "去掉市字"),
    ("四川成都→成都",      "city", "replace", "四川成都",      "成都",   "{}", 10, 1, "去掉省份前缀"),
    ("北京市→北京",        "city", "replace", "北京市",        "北京",   "{}", 10, 1, ""),
    ("上海市→上海",        "city", "replace", "上海市",        "上海",   "{}", 10, 1, ""),
    ("广州市→广州",        "city", "replace", "广州市",        "广州",   "{}", 10, 1, ""),
    ("深圳市→深圳",        "city", "replace", "深圳市",        "深圳",   "{}", 10, 1, ""),
    ("杭州市→杭州",        "city", "replace", "杭州市",        "杭州",   "{}", 10, 1, ""),
    ("城市别名映射",        "city", "map",    "",               "",      '{"蓉":"成都","魔都":"上海","帝都":"北京","羊城":"广州","鹏城":"深圳"}', 20, 1, "城市别名映射"),
    # 学历标准化
    ("大学本科→本科",      "education", "replace", "大学本科",  "本科",  "{}", 10, 1, ""),
    ("本科及以上→本科",    "education", "replace", "本科及以上","本科",  "{}", 10, 1, ""),
    ("硕士研究生→硕士",    "education", "replace", "硕士研究生","硕士",  "{}", 10, 1, ""),
    ("博士研究生→博士",    "education", "replace", "博士研究生","博士",  "{}", 10, 1, ""),
    ("学历不限→不限",      "education", "regex",   "学历不限|不限学历", "不限", "{}", 10, 1, ""),
    # 公司名
    ("公司后缀清理",        "company", "regex",   "有限公司$|股份有限$|有限责任$|分公司$", "", "{}", 50, 1, "去掉公司后缀"),
    ("公司空格清理",        "company", "regex",   "\\s+",       "",    "{}", 90, 1, ""),
    # 标题清洗
    ("标题空格清理",        "title",   "regex",   "\\s+",       " ",   "{}", 90, 1, ""),
    ("招聘前缀清理",        "title",   "regex",   "^(招聘|急聘|诚聘|招|高薪聘请)[：:]?", "", "{}", 30, 1, "去掉招聘前缀"),
    ("方括号标签清理",      "title",   "regex",   "\\[[^\\]]*\\]", "",   "{}", 40, 1, "去掉[内推][实习]等标签"),
]

# ========================================================================
# 7. 真实ODS脏数据（模拟真实爬取结果）
# ========================================================================
SEED_ODS = [
    # 真实招聘网站常见格式
    '{"title":"招聘：高级前端开发工程师","company":"字节跳动有限公司","salary_text":"25K-35K","city":"北京市","education":"大学本科","experience":"3-5年","source":"Boss直聘"}',
    '{"title":"急聘Java后端开发（成都）","company":" 腾讯科技股份有限 ","salary_text":"18000-30000元/月","city":"四川成都","education":"硕士研究生","experience":"3年以上","source":"拉勾"}',
    '{"title":"产品经理（成都）","company":"美团","salary_text":"12k-20k","city":"成都","education":"本科及以上","experience":"1-3年","source":"猎聘"}',
    '{"title":"数据分析师","company":"蚂蚁集团","salary_text":"15K-25K","city":"成都市","education":"硕士","experience":"不限","source":"内推"}',
    '{"title":"嵌入式软件开发工程师","company":"中兴通讯","salary_text":"10k-18k","city":"绵阳市","education":"本科","experience":"3-5年","source":"校招"}',
    '{"title":"招聘：前端开发实习生","company":"小红书有限公司","salary_text":"200-300/天","city":"上海市","education":"本科","experience":"应届","source":"实习僧"}',
    '{"title":"AI算法工程师(搜索推荐)","company":"百度股份有限公司","salary_text":"25K-40K","city":"北京市","education":"博士研究生","experience":"不限","source":"社招"}',
    '{"title":"云计算运维开发","company":"阿里云","salary_text":"20k-35k","city":"杭州","education":"本科","experience":"5年以上","source":"猎头"}',
    '{"title":"诚聘：测试开发工程师","company":"拼多多","salary_text":"18K-30K","city":"上海市","education":"本科","experience":"3-5年","source":"社招"}',
    '{"title":"Go后端开发","company":"字节跳动","salary_text":"25K-40K","city":"成都","education":"本科","experience":"3-5年","source":"Boss直聘"}',
    '{"title":"资深产品经理/总监","company":"蚂蚁集团","salary_text":"30K-50K","city":"杭州","education":"硕士","experience":"5-10年","source":"猎头"}',
    '{"title":"招聘 运维开发工程师（SRE方向）","company":" 华为技术有限公司 ","salary_text":"25k-40k","city":"成都市","education":"本科及","experience":"5年以上","source":"社招"}',
    '{"title":"高薪聘请Python后端开发","company":"知乎","salary_text":"20K-35K","city":"北京市","education":"硕士研究生","experience":"3-5年","source":"拉勾"}',
    '{"title":"UI/UX 视觉设计师","company":"网易","salary_text":"15K-25K","city":"广州","education":"大学本科","experience":"1-3年","source":"猎聘"}',
    '{"title":"全栈开发工程师","company":"小红书有限公司","salary_text":"25K-40K","city":"上海市","education":"本科及以上","experience":"3-5年","source":"Boss直聘"}',
    # 重复数据（测试去重）
    '{"title":"招聘：高级前端开发工程师","company":"字节跳动有限公司","salary_text":"25K-35K","city":"北京市","education":"大学本科","experience":"3-5年","source":"Boss直聘"}',
    # 更多脏格式
    '{"title":"【成都】前端技术专家 P7-P8","company":" 阿里巴巴集团  ","salary_text":"40k-60k","city":"成都市","education":"硕士及","experience":"5-10年","source":"猎头"}',
    '{"title":"[内推] [成都] Java 高级/架构师 25k-45k","company":" 字节跳动","salary_text":"25k-45k","city":"成都","education":"本科","experience":"5-10年","source":"内推"}',
    '{"title":"C++/QT 桌面应用开发 (成都)","company":"中科曙光","salary_text":"15K-25K","city":"成都","education":"本科","experience":"3-5年","source":"社招"}',
    # V2EX 网络爬取格式
    '{"title":"[实习] Casbin 开源社区研发实习生招募！远程办公","company":"Casbin","salary_text":"面议","city":"远程","education":"不限","experience":"不限","source":"V2EX"}',
    '{"title":"高级 Android 安全研究 / 逆向工程工程师","company":"安全公司","salary_text":"30K-50K","city":"上海","education":"本科","experience":"3-5年","source":"V2EX"}',
    '{"title":"莉莉丝游戏招聘测试经理/测试开发工程师","company":"莉莉丝游戏","salary_text":"25K-40K","city":"上海","education":"本科","experience":"5年","source":"V2EX"}',
    '{"title":"省属国企数科公司招大模型应用/平台工程师","company":"省属国企数科","salary_text":"15W-25W","city":"广州","education":"硕士","experience":"3年","source":"V2EX"}',
    '{"title":"Python开发 B2B自研产品 技术驱动","company":"B2B公司","salary_text":"18K-30K","city":"上海","education":"本科","experience":"3年","source":"V2EX"}',
    '{"title":"[成都] 高级硬件工程师","company":"硬件公司","salary_text":"20K-35K","city":"成都","education":"本科","experience":"5年","source":"V2EX"}',
    '{"title":"[远程全职] 华人团队 AI+预测市场 后端/AI工程师","company":"AI团队","salary_text":"5000U-8000U","city":"远程","education":"不限","experience":"不限","source":"V2EX"}',
    '{"title":"Crypto CEX 诚聘 风控业务分析师","company":"CEX","salary_text":"5000U-8000U","city":"远程","education":"本科","experience":"3年","source":"V2EX"}',
    '{"title":"Go 研发和 Python 爬虫岗位","company":"科技公司","salary_text":"20K-35K","city":"未知","education":"本科","experience":"3年","source":"V2EX"}',
    # GitHub Tending 技术话题
    '{"title":"Hello 算法 动画图解数据结构与算法","company":"krahets","salary_text":"面议","city":"远程","education":"不限","experience":"不限","source":"GitHub"}',
    '{"title":"AI Agent 智能助手开发框架 LangBot","company":"LangBot","salary_text":"面议","city":"远程","education":"不限","experience":"不限","source":"GitHub"}',
    '{"title":"沉浸式双语网页翻译扩展 开发","company":"immersive-translate","salary_text":"面议","city":"远程","education":"不限","experience":"不限","source":"GitHub"}',
    '{"title":"生产级多平台智能机器人开发平台","company":"AstrBot","salary_text":"面议","city":"远程","education":"不限","experience":"不限","source":"GitHub"}',
    # Python.org Jobs
    '{"title":"Python Web 后端开发工程师","company":"Python Software Foundation","salary_text":"80K-120K","city":"远程","education":"本科","experience":"3年以上","source":"Python.org"}',
    '{"title":"Django 全栈开发（远程）","company":"Open Source Collective","salary_text":"60K-90K","city":"远程","education":"本科","experience":"2年以上","source":"Python.org"}',
]

# ========================================================================
# 清洗后的岗位数据（直接入库）
# ========================================================================
SEED_CLEAN_JOBS = [
    ("前端开发工程师",  "字节跳动",  15.0, 25.0, "成都", "本科", "3-5年", "前端", "{\"skills\":[\"Vue\",\"React\",\"TypeScript\"]}"),
    ("Java后端工程师",  "腾讯云",    18.0, 30.0, "成都", "本科", "3-5年", "后端", "{\"skills\":[\"Java\",\"Spring\",\"微服务\"]}"),
    ("产品经理",        "美团",      12.0, 20.0, "成都", "本科", "1-3年", "产品", "{\"skills\":[\"数据分析\",\"Axure\",\"用户研究\"]}"),
    ("数据分析师",      "蚂蚁集团",  15.0, 25.0, "成都", "硕士", "1-3年", "数据", "{\"skills\":[\"Python\",\"SQL\",\"Tableau\"]}"),
    ("嵌入式软件工程师","中兴通讯",  10.0, 18.0, "绵阳", "本科", "3-5年", "嵌入式","{\"skills\":[\"C/C++\",\"Linux\",\"RTOS\"]}"),
]

# ========================================================================
# 统计数据
# ========================================================================
SEED_DAILY_STATS = []
for i in range(30):
    d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
    SEED_DAILY_STATS.append((d, 10 + i % 5, i % 3, 8 + i % 4))

SEED_CITY_STATS = [
    ("成都", 245, 104.07, 30.57), ("绵阳", 89, 104.68, 31.47),
    ("重庆", 156, 106.55, 29.57), ("北京", 320, 116.41, 39.91),
    ("上海", 280, 121.47, 31.23), ("深圳", 210, 114.07, 22.55),
    ("杭州", 175, 120.15, 30.28), ("武汉", 130, 114.28, 30.58),
]


# ========================================================================
# 执行种子
# ========================================================================
async def run_seed(quick: bool = False, api_base: str = "http://localhost:9000"):
    """运行种子数据初始化。不依赖后端 API 运行，所有数据直接写入 SQLite。"""
    import datetime as _dt
    seed_users, seed_admin_username, seed_admin_password = build_seed_users()
    
    # 创建数据库表（使用 SQLAlchemy，异步引擎需用 run_sync）
    from sqlalchemy import create_engine
    # 从 DATABASE_URL 创建同步引擎用于建表
    db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./career_platform.db")
    sync_url = db_url.replace("sqlite+aiosqlite://", "sqlite://").replace("+aiomysql", "").replace("+asyncpg", "")
    sync_engine = create_engine(sync_url)
    from app.models import models
    models.Base.metadata.create_all(bind=sync_engine)
    sync_engine.dispose()
    print("  ✅ 表结构已创建")
    
    conn = sqlite3.connect("career_platform.db")
    cur = conn.cursor()
    
    # 1. 注册用户（直接插入含 bcrypt 哈希的 SQL，不经过 API）
    print("\n📝 注册用户...")
    for row in seed_users:
        username, email, hashed_pw, role, nickname, major, city, position, stage = row
        # 检查是否已存在
        exists = cur.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if exists:
            print(f"  ➖ {username} (已存在)")
            continue
        # 用预哈希密码直接插入（含 is_verified，避免读 NULL 触发 UserOut 校验失败）
        cur.execute(
            "INSERT INTO users (username,email,hashed_password,nickname,role,major,target_city,target_position,current_stage,status,is_verified,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (username, email, hashed_pw, nickname, role, major, city, position, stage, "ACTIVE", 1, now, now)
        )
        print(f"  ✅ {username}")
    
    # 2. 更新用户画像（确保所有用户字段完整）
    print("\n👤 更新用户画像...")
    for row in seed_users:
        username, email, hashed_pw, role, nickname, major, city, position, stage = row
        cur.execute(
            "UPDATE users SET role=?, major=?, target_city=?, target_position=?, current_stage=?, nickname=? WHERE username=?",
            (role, major, city, position, stage, nickname, username)
        )
    print(f"  ✅ {len(seed_users)} 用户已更新")
    
    # 2. 数字员工
    if not quick:
        print("\n🤖 创建数字员工...")
        for name, role_type, model, skills, prompt, temp, status in SEED_AGENTS:
            cur.execute(
                "INSERT OR IGNORE INTO agents (name,role_type,model,skills,system_prompt,status,temperature,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (name, role_type, model, skills, prompt, status, temp, now, now)
            )
        print(f"  ✅ {len(SEED_AGENTS)} 个数字员工")
    
    # 3. 数据源
    print("\n📡 数据源...")
    for name, url, stype, freq in SEED_SOURCES:
        cur.execute(
            "INSERT OR IGNORE INTO data_sources (name,url,scraper_type,frequency,status,selector_config,headers,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (name, url, stype, freq, "active", "{}", "{}", now)
        )
    print(f"  ✅ {len(SEED_SOURCES)} 个数据源")
    
    # 4. 频道（聊天室）
    if not quick:
        print("\n📢 创建频道...")
        for name, desc, rtype, tags in SEED_ROOMS:
            cur.execute(
                "INSERT OR IGNORE INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES (?,?,?,?,?,?)",
                (name, desc, rtype, tags, 1, now)
            )
        print(f"  ✅ {len(SEED_ROOMS)} 个频道")
        
        # 让所有用户加入前3个频道
        # 让所有用户加入前3个频道
        user_ids = [r[0] for r in cur.execute("SELECT id FROM users ORDER BY id").fetchall()]
        room_ids = [r[0] for r in cur.execute("SELECT id FROM chat_rooms").fetchall()]
        for uid in user_ids:
            for rid in room_ids[:4]:
                cur.execute(
                    "INSERT OR IGNORE INTO chat_room_members (room_id,user_id,joined_at,is_muted) VALUES (?,?,?,0)",
                    (rid, uid, now)
                )
        print(f"  ✅ 频道成员已分配")
        
        # 消息
        for room_id, user_idx, content in SEED_MESSAGES:
            uid = user_ids[user_idx % len(user_ids)]
            cur.execute(
                "INSERT OR IGNORE INTO chat_messages (id,room_id,user_id,content,created_at) VALUES (?,?,?,?,?)",
                (len(SEED_MESSAGES) + room_id * 100 + user_idx, room_id, uid, content, now)
            )
        print(f"  ✅ {len(SEED_MESSAGES)} 条频道消息")
    
    # 5. 清洗规则
    print("\n📐 清洗规则...")
    for name, field, rtype, pattern, repl, mapping, priority, enabled, desc in SEED_RULES:
        cur.execute(
            "INSERT OR IGNORE INTO cleaning_rules (name,field,rule_type,pattern,replacement,mapping,priority,enabled,description,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (name, field, rtype, pattern, repl, mapping, priority, enabled, desc, now, now)
        )
    print(f"  ✅ {len(SEED_RULES)} 条清洗规则")
    
    # 6. ODS 原始数据
    if not quick:
        print("\n📦 注入 ODS 原始数据...")
        # 找第一个数据源
        src = cur.execute("SELECT id FROM data_sources LIMIT 1").fetchone()
        src_id = src[0] if src else 1
        for ods_json in SEED_ODS:
            cur.execute(
                "INSERT INTO ods_collected_records (source_id,raw_content,url,processed,collected_at) VALUES (?,?,?,?,?)",
                (src_id, ods_json, "https://scraped.jobs/real", 0, now)
            )
        print(f"  ✅ {len(SEED_ODS)} 条 ODS 记录")
    
    # 7. 清洗后岗位
    if not quick:
        print("\n💼 预置岗位数据...")
        for title, company, smin, smax, city, edu, exp, cat, extra in SEED_CLEAN_JOBS:
            cur.execute(
                "INSERT OR IGNORE INTO dwd_job_posts (title,company,salary_min,salary_max,city,education,experience,category,description,source,source_url,publish_date,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (title, company, smin, smax, city, edu, exp, cat, extra, "seed", "https://careerplan.com", today, now)
            )
        print(f"  ✅ {len(SEED_CLEAN_JOBS)} 条岗位")
        
        # 统计
        for d, suc, fail, new_rec in SEED_DAILY_STATS:
            cur.execute(
                "INSERT OR IGNORE INTO dws_source_daily_stats (stat_date,source_id,source_name,success_count,fail_count,new_records,created_at) VALUES (?,?,?,?,?,?,?)",
                (d, 1, "四川省教育厅", suc, fail, new_rec, now)
            )
        for city, count, lng, lat in SEED_CITY_STATS:
            cur.execute(
                "INSERT OR IGNORE INTO dws_location_stats (stat_date,city,job_count,longitude,latitude,created_at) VALUES (?,?,?,?,?,?)",
                (today, city, count, lng, lat, now)
            )
        print(f"  ✅ 30 天统计 + 8 城市地域")
    
    conn.commit()
    conn.close()
    
    # 8. 运行清洗管道（可选，需后端已启动）
    if not quick:
        print("\n🔄 运行清洗管道...")
        try:
            import httpx
            async with httpx.AsyncClient(base_url=api_base, timeout=30) as c2:
                r = await c2.post(
                    "/api/v1/auth/login",
                    json={
                        "username": seed_admin_username,
                        "password": seed_admin_password,
                    },
                )
                if r.status_code == 200:
                    hdrs = {"Authorization": f"Bearer {r.json()['data']['access_token']}"}
                    clean = await c2.post("/api/v1/datacollection/cleaning/run", json={}, headers=hdrs)
                    if clean.status_code == 200:
                        d = clean.json()["data"]
                        print(f"  ✅ 清洗管道: {d['total']} 处理, {d['cleaned']} 入库, {d['duplicates_skipped']} 去重")
        except Exception as e:
            print(f"  ⚠️ 清洗管道跳过（启动后端后重跑 seed.py 会自动清洗）: {e}")
    
    # 汇总
    conn = sqlite3.connect("career_platform.db")
    cur = conn.cursor()
    print(f"\n{'='*50}")
    print(f"  📊 初始化完成")
    print(f"  {'='*50}")
    print(f"  用户:        {cur.execute('SELECT COUNT(*) FROM users').fetchone()[0]}")
    print(f"  数字员工:    {cur.execute('SELECT COUNT(*) FROM agents').fetchone()[0]}")
    print(f"  数据源:      {cur.execute('SELECT COUNT(*) FROM data_sources').fetchone()[0]}")
    print(f"  频道:        {cur.execute('SELECT COUNT(*) FROM chat_rooms').fetchone()[0]}")
    print(f"  频道消息:    {cur.execute('SELECT COUNT(*) FROM chat_messages').fetchone()[0]}")
    print(f"  清洗规则:    {cur.execute('SELECT COUNT(*) FROM cleaning_rules').fetchone()[0]}")
    print(f"  ODS 原始:    {cur.execute('SELECT COUNT(*) FROM ods_collected_records').fetchone()[0]}")
    print(f"  DWD 岗位:    {cur.execute('SELECT COUNT(*) FROM dwd_job_posts').fetchone()[0]}")
    conn.close()
    print("\n  🔐 种子账号密码来自环境配置，脚本不会回显")
    print(f"{'='*50}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CareerPlan 初始化脚本")
    parser.add_argument("--quick", action="store_true", help="仅初始化基础数据")
    parser.add_argument("--api", default="http://localhost:9000", help="后端地址")
    args = parser.parse_args()
    
    asyncio.run(run_seed(quick=args.quick, api_base=args.api))
