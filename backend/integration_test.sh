#!/bin/bash
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate
export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"

# Seed data
python << 'PYEOF'
import httpx, asyncio, sqlite3, datetime

async def seed():
    async with httpx.AsyncClient(base_url='http://localhost:9000') as c:
        await c.post('/api/v1/auth/register', json={'username':'admin','email':'admin@test.com','password':'admin123'})
    
    conn = sqlite3.connect('career_platform.db')
    conn.execute("UPDATE users SET role='ADMIN', major='计算机科学与技术', target_city='成都', target_position='前端开发工程师', current_stage='应届生' WHERE id=1")
    now = datetime.datetime.now().isoformat()
    
    conn.execute('INSERT INTO agents (name,role_type,model,skills,system_prompt,status,temperature,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
        ('政策解读专员','policy_analyst','deepseek-chat','["query_career_data","extract_keywords"]','你是就业政策专家，解读最新就业政策，包括考研、春招、落户等。','active',0.7,now,now))
    conn.execute('INSERT INTO agents (name,role_type,model,skills,system_prompt,status,temperature,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
        ('就业数据分析员','data_analyst','deepseek-chat','["query_career_data"]','你擅长分析就业市场数据，给出行业趋势与城市对比。','active',0.7,now,now))
    
    conn.execute('INSERT INTO data_sources (name,url,scraper_type,frequency,status,selector_config,headers,created_at) VALUES (?,?,?,?,?,?,?,?)',
        ('四川省教育厅','https://edu.sc.gov.cn/','static','daily','active','{}','{}',now))
    
    conn.execute('INSERT INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES (?,?,?,?,?,?)',
        ('成都前端求职群','成都地区前端岗位求职交流','group','["成都","前端","求职"]',1,now))
    conn.execute('INSERT INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES (?,?,?,?,?,?)',
        ('计算机考研交流群','计算机考研备考交流','group','["考研","计算机"]',1,now))
    conn.execute('INSERT INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES (?,?,?,?,?,?)',
        ('全国实习信息群','全国各地实习信息分享','group','["实习","全国"]',1,now))
    
    conn.execute('INSERT INTO chat_room_members (room_id,user_id,joined_at,is_muted) VALUES (?,?,?,?)',
        (1,1,now,0))
    conn.commit()
    conn.close()
    print('✅ Seed complete')

asyncio.run(seed())
PYEOF

# Run tests
python << 'PYEOF'
import httpx, asyncio

async def test():
    base = 'http://localhost:9000'
    passed = 0; failed = 0
    
    async with httpx.AsyncClient(base_url=base) as c:
        r = await c.post('/api/v1/auth/login', json={'username':'admin','password':'admin123'})
        assert r.status_code == 200, f"Login: {r.text}"
        token = r.json()['data']['access_token']
        h = {'Authorization': f'Bearer {token}'}
        
        tests = [
            ("Admin: Get Settings", "GET", "/api/v1/admin/settings"),
            ("Admin: Get Skills", "GET", "/api/v1/admin/skills"),
            ("Admin: Update Settings", "PUT", "/api/v1/admin/settings", {"settings": {"system_name": "测试平台", "scraper_timeout": 60}}),
            ("Admin: Get Matching Rules", "GET", "/api/v1/admin/matching-rules"),
            ("Admin: Update Matching", "PUT", "/api/v1/admin/matching-rules", {"enabled": True, "match_tags": ["target_city","major"]}),
            ("Recommend: Group Match", "GET", "/api/v1/chat/recommended"),
            ("Agent: Talk with context", "POST", "/api/v1/agents/1/talk", {"message": "成都前端就业形势如何？"}, 
                check=lambda d: len(d.get("data",{}).get("reply","")) > 10),
        ]
        
        for t in tests:
            try:
                name, method, path = t[0], t[1], t[2]
                body = t[3] if len(t) > 3 else None
                check_fn = None
                if len(t) > 4: check_fn = t[4]
                
                if method == 'GET':
                    r = await c.get(path, headers=h)
                else:
                    r = await c.post(path if method=='POST' else path, json=body, headers=h)
                
                if r.status_code != 200:
                    print(f'  ❌ {name}: {r.status_code} — {r.text[:60]}')
                    failed += 1
                else:
                    if check_fn:
                        try:
                            check_fn(r.json())
                        except Exception as e:
                            print(f'  ❌ {name}: check failed — {e}')
                            failed += 1
                            continue
                    print(f'  ✅ {name}')
                    passed += 1
            except Exception as e:
                print(f'  ❌ {name}: {e}')
                failed += 1
        
        print(f'\n{"="*40}')
        print(f'   RESULTS: {passed} passed, {failed} failed')
        print(f'{"="*40}')

asyncio.run(test())
PYEOF
