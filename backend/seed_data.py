#!/usr/bin/env python
"""Comprehensive seed data for the career platform"""
import httpx, asyncio, sqlite3, datetime

SEED_USERS = [
    {"username":"admin","email":"admin@test.com","password":"admin123","role":"admin","nickname":"管理员","major":"计算机科学与技术","city":"成都","position":"前端开发工程师","stage":"应届生"},
    {"username":"zhangsan","email":"zs@test.com","password":"123456","role":"USER","nickname":"张三","major":"软件工程","city":"成都","position":"Java后端","stage":"应届生"},
    {"username":"lisi","email":"ls@test.com","password":"123456","role":"USER","nickname":"李四","major":"电子信息工程","city":"绵阳","position":"嵌入式开发","stage":"大三"},
    {"username":"wangwu","email":"ww@test.com","password":"123456","role":"USER","nickname":"王五","major":"计算机科学与技术","city":"成都","position":"产品经理","stage":"研一"},
    {"username":"zhaoliu","email":"zl@test.com","password":"123456","role":"USER","nickname":"赵六","major":"数学与应用数学","city":"重庆","position":"数据科学","stage":"应届生"},
    {"username":"sunqi","email":"sq@test.com","password":"123456","role":"USER","nickname":"孙七","major":"英语","city":"成都","position":"运营","stage":"大四"},
]

SEED_AGENTS = [
    ("政策解读专员","policy_analyst","deepseek-chat",'["query_career_data","extract_keywords"]',"你是国家级就业政策专家。精通考研、考公、落户、创业补贴、基层项目等各类政策，能够用通俗易懂的语言解读最新政策文件。回答时结合用户专业背景给出个性化建议。"),
    ("就业数据分析员","data_analyst","deepseek-chat",'["query_career_data"]',"你是资深就业市场分析师。精通行业趋势、薪资统计、城市对比分析。用数据说话，给出有依据的职业建议。"),
    ("安全审核员","safety_auditor","deepseek-chat",'["analyze_message_safety"]',"你是聊天安全审核专家。负责识别不当言论、诈骗信息、广告骚扰等。严格但公正。"),
]

SEED_SOURCES = [
    ("四川省教育厅","https://edu.sc.gov.cn/","static","daily"),
    ("人社部就业信息","https://www.mohrss.gov.cn/SYrlzyhshbzb/zwgk/gggs/","static","daily"),
    ("成都人才网","https://www.rc114.com/","api","daily"),
    ("四川省人社厅","https://rst.sc.gov.cn/","static","weekly"),
    ("就业岗位采集(测试)","mock://test-job-source","mock_job","daily"),
]

SEED_ROOMS = [
    ("成都前端求职群","成都地区前端/HTML5/小程序岗位交流","group",'["成都","前端","求职","2025届"]'),
    ("Java后端开发交流","Java/Spring Boot/微服务技术交流与内推","group",'["后端","Java","内推"]'),
    ("考研上岸交流群","考研数学/英语/政治备考经验分享","group",'["考研","备考","数学"]'),
    ("产品&运营求职群","产品经理/运营岗位求职与面试经验","group",'["产品","运营","求职","面试"]'),
    ("成都实习信息群","成都地区实习岗位内推与分享","group",'["成都","实习","内推","2025届"]'),
    ("AI/算法求职群","机器学习/NLP/CV算法岗求职交流","group",'["AI","算法","机器学习"]'),
    ("全国公考备考群","公务员/事业单位考试资料与经验","group",'["公考","事业单位","行测","申论"]'),
]

SEED_JOBS = [
    ("前端开发工程师","字节跳动",15000,25000,"成都","本科","全职","互联网",'{"skills":["Vue","React","TypeScript"],"benefits":["六险一金","弹性工作"]}'),
    ("Java后端工程师","腾讯云",18000,30000,"成都","本科","全职","互联网",'{"skills":["Java","Spring","微服务"],"benefits":["股票期权","免费三餐"]}'),
    ("产品经理","美团",12000,20000,"成都","本科","全职","互联网",'{"skills":["数据分析","Axure","用户研究"],"benefits":["15薪","补充公积金"]}'),
    ("数据分析师","蚂蚁集团",15000,25000,"成都","硕士","全职","金融科技",'{"skills":["Python","SQL","Tableau"],"benefits":["弹性办公","年终奖"]}'),
    ("嵌入式软件工程师","中兴通讯",10000,18000,"绵阳","本科","全职","通信",'{"skills":["C/C++","Linux","RTOS"],"benefits":["住房补贴","班车"]}'),
]

now = datetime.datetime.now().isoformat()
today = datetime.date.today().isoformat()

async def seed():
    async with httpx.AsyncClient(base_url="http://localhost:9000") as c:
        for u in SEED_USERS:
            try:
                await c.post("/api/v1/auth/register", json={
                    "username": u["username"], "email": u["email"],
                    "password": u["password"], "nickname": u["nickname"]
                })
                print(f"  Registered: {u['username']}")
            except:
                print(f"  Skip (exists): {u['username']}")
    
    conn = sqlite3.connect("career_platform.db")
    cur = conn.cursor()
    
    # Update profiles and roles  
    # Note: SQLAlchemy Enum stores the NAME not VALUE, so use uppercase
    for u in SEED_USERS:
        role_value = u["role"].upper()  # e.g., 'admin' → 'ADMIN' for enum name
        cur.execute(
            "UPDATE users SET role=?, major=?, target_city=?, target_position=?, current_stage=? WHERE username=?",
            (role_value, u["major"], u["city"], u["position"], u["stage"], u["username"])
        )
    print("  ✅ User profiles updated")
    
    # Agents
    for name, role_type, model, skills, prompt in SEED_AGENTS:
        cur.execute(
            "INSERT OR IGNORE INTO agents (name,role_type,model,skills,system_prompt,status,temperature,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (name, role_type, model, skills, prompt, "active", 0.7, now, now)
        )
    print("  ✅ Agents seeded")
    
    # Data Sources
    for name, url, stype, freq in SEED_SOURCES:
        cur.execute(
            "INSERT OR IGNORE INTO data_sources (name,url,scraper_type,frequency,status,selector_config,headers,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (name, url, stype, freq, "active", "{}", "{}", now)
        )
    print("  ✅ Data sources seeded")
    
    # Chat Rooms
    for name, desc, rtype, tags in SEED_ROOMS:
        cur.execute(
            "INSERT OR IGNORE INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES (?,?,?,?,?,?)",
            (name, desc, rtype, tags, 1, now)
        )
    
    # Add all users to room 1, and distribute across rooms
    user_ids = [r[0] for r in cur.execute("SELECT id FROM users").fetchall()]
    room_ids = [r[0] for r in cur.execute("SELECT id FROM chat_rooms").fetchall()]
    for uid in user_ids:
        for rid in room_ids[:3]:  # Each user joins first 3 rooms
            try:
                cur.execute(
                    "INSERT OR IGNORE INTO chat_room_members (room_id,user_id,joined_at,is_muted) VALUES (?,?,?,0)",
                    (rid, uid, now)
                )
            except: pass
    print("  ✅ Chat rooms seeded with members")
    
    # Chat messages
    sample_msgs = [
        (1, "大家好！我是新来的，请问成都有哪些前端公司比较好？"),
        (1, "推荐看看字节和腾讯云在成都的团队，待遇都不错"),
        (1, "有没有人面过美团的成都前端岗？"),
        (2, "Spring Boot 3.0 新特性有人了解吗？"),
        (2, "内推：腾讯云成都招Java，欢迎私聊"),
        (3, "考研数学一140分经验分享" + "..." * 10),
        (3, "有没有考电子科大的研友？"),
    ]
    for uid_idx, (rid, content) in enumerate(sample_msgs):
        uid = user_ids[uid_idx % len(user_ids)]
        cur.execute(
            "INSERT INTO chat_messages (room_id,user_id,content,created_at) VALUES (?,?,?,?)",
            (rid, uid, content, now)
        )
    print("  ✅ Chat messages seeded")
    
    # Job posts (clean)
    for title, company, smin, smax, city, edu, exp, cat, extra in SEED_JOBS:
        cur.execute(
            "INSERT INTO dwd_job_posts (title,company,salary_min,salary_max,city,education,experience,category,description,source,source_url,publish_date,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (title, company, smin, smax, city, edu, exp, cat, extra, "scraper", "https://example.com/job", today, now)
        )
    print("  ✅ Clean job posts seeded")
    
    # Dirty raw data (for cleaning pipeline demo)
    DIRTY_RECORDS = [
        '{"title":"招聘前端开发工程师","company":"字节跳动","salary_text":"15K-25K","city":"成都市","education":"大学本科","experience":"3-5年","source":"拉勾","source_url":"https://a.com/1"}',
        '{"title":"急聘Java后端开发","company":"腾讯科技","salary_text":"18000-30000元/月","city":"四川成都","education":"硕士研究生","experience":"3年以上","source":"Boss直聘","source_url":"https://b.com/2"}',
        '{"title":"产品经理（成都）","company":"美团","salary_text":"12k-20k","city":"成都","education":"本科","experience":"1-3年","source":"猎聘","source_url":"https://c.com/3"}',
        '{"title":"数据分析师-成都","company":"蚂蚁集团","salary_text":"15K-25K","city":"成都市","education":"硕士","experience":"不限","source":"内推","source_url":"https://d.com/4"}',
        '{"title":"嵌入式软件开发","company":"中兴通讯","salary_text":"10k-18k","city":"绵阳市","education":"本科","experience":"3-5年","source":"校招","source_url":"https://e.com/5"}',
        '{"title":"前端开发（实习）","company":"小红书","salary_text":"200-300/天","city":"上海市","education":"本科","experience":"应届","source":"实习僧","source_url":"https://f.com/6"}',
        '{"title":"AI算法工程师","company":"百度","salary_text":"25K-40K","city":"北京市","education":"博士研究生","experience":"不限","source":"社招","source_url":"https://g.com/7"}',
        '{"title":"运维开发工程师","company":"阿里云","salary_text":"20k-35k","city":"杭州","education":"本科","experience":"5年以上","source":"猎头","source_url":"https://h.com/8"}',
        '{"title":"测试开发工程师","company":"拼多多","salary_text":"18K-30K","city":"上海市","education":"本科","experience":"3-5年","source":"社招","source_url":"https://i.com/9"}',
        # 脏数据：重复 + 格式不一致
        '{"title":"招聘前端开发工程师","company":"字节跳动","salary_text":"15K-25K","city":"成都市","education":"大学本科","experience":"3-5年","source":"拉勾","source_url":"https://a.com/1-duplicate"}',
        '{"title":"前端开发","company":" 字节跳动 ","salary_text":" 15K - 25K ","city":"成都","education":"本科及以上","experience":"3年以上","source":"内推","source_url":"https://j.com/10"}',
    ]
    for dirty_json in DIRTY_RECORDS:
        cur.execute(
            "INSERT INTO ods_collected_records (source_id,raw_content,url,processed,collected_at) VALUES (?,?,?,?,?)",
            (5, dirty_json, "https://mock-source.com", 0, now)
        )
    print("  ✅ Dirty raw records seeded (for cleaning demo)")
    
    # 关闭 SQLite 连接再重新打开（API 调用期间先释放）
    conn.close()
    
    # 自动执行清洗 + 演示自动化采集清洗管道
    try:
        async with httpx.AsyncClient(base_url="http://localhost:9000") as c:
            r = await c.post("/api/v1/auth/login", json={"username":"admin","password":"admin123"})
            if r.status_code == 200:
                token = r.json()["data"]["access_token"]
                headers = {"Authorization": f"Bearer {token}"}
                clean_r = await c.post("/api/v1/datacollection/cleaning/run", json={}, headers=headers)
                if clean_r.status_code == 200:
                    data = clean_r.json()["data"]
                    print(f"  ✅ Auto-clean: {data['total']} total, {data['cleaned']} cleaned, {data['duplicates_skipped']} dup_skipped")
                
                # 演示自动化：触发 mock_job 采集（自动清洗钩子会自动运行）
                scrape_r = await c.post("/api/v1/datacollection/sources/5/scrape", json={}, headers=headers)
                if scrape_r.status_code == 200:
                    d = scrape_r.json()["data"]
                    print(f"  ✅ Mock-job scrape: {d.get('auto_clean',{}).get('cleaned','?')} records auto-cleaned")
    except Exception as e:
        print(f"  ⚠️ Auto-clean: {e}")
    conn = sqlite3.connect("career_platform.db")
    cur = conn.cursor()
    
    # Daily stats
    for i in range(30):
        d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        cur.execute(
            "INSERT OR IGNORE INTO dws_source_daily_stats (stat_date,source_id,source_name,success_count,fail_count,new_records,created_at) VALUES (?,?,?,?,?,?,?)",
            (d, 1, "四川省教育厅", 10 + i % 5, i % 3, 8 + i % 4, now)
        )
    print("  ✅ Daily stats seeded (30 days of trend data)")
    
    # Location stats
    cities = [
        ("成都", 245, 104.07, 30.57),
        ("绵阳", 89, 104.68, 31.47),
        ("重庆", 156, 106.55, 29.57),
        ("北京", 320, 116.41, 39.91),
        ("上海", 280, 121.47, 31.23),
        ("深圳", 210, 114.07, 22.55),
        ("杭州", 175, 120.15, 30.28),
        ("武汉", 130, 114.28, 30.58),
    ]
    for city, count, lng, lat in cities:
        cur.execute(
            "INSERT OR IGNORE INTO dws_location_stats (stat_date,city,job_count,longitude,latitude,created_at) VALUES (?,?,?,?,?,?)",
            (today, city, count, lng, lat, now)
        )
    print("  ✅ Location stats seeded")
    
    # Moderation records (a few for demo)
    for msg_id in [1, 2]:
        cur.execute(
            "INSERT INTO moderation_records (message_id,risk_level,risk_category,analysis,reviewed,action_taken,created_at) VALUES (?,?,?,?,?,?,?)",
            (msg_id, "normal", "", "内容正常，无需处理", 1, "ignore", now)
        )
    cur.execute(
        "INSERT INTO moderation_records (message_id,risk_level,risk_category,analysis,reviewed,action_taken,created_at) VALUES (?,?,?,?,?,?,?)",
        (4, "low", "联系方式", "消息中包含联系方式关键词，建议观察", 0, None, now)
    )
    print("  ✅ Moderation records seeded")
    
    conn.commit()
    conn.close()
    print("\n✅✅✅ SEED COMPLETE!")
    print(f"   Users: {len(SEED_USERS)}")
    print(f"   Agents: {len(SEED_AGENTS)}")
    print(f"   Sources: {len(SEED_SOURCES)}")
    print(f"   Rooms: {len(SEED_ROOMS)}")
    print(f"   Jobs: {len(SEED_JOBS)}")
    print(f"   Cities (stats): {len(cities)}")

asyncio.run(seed())
