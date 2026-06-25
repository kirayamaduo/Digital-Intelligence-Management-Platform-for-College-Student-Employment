#!/bin/bash
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate
export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"

# Seed data
python << 'PYEOF'
import httpx, asyncio, sqlite3, datetime

async def seed():
    async with httpx.AsyncClient(base_url='http://localhost:8000') as c:
        await c.post('/api/v1/auth/register', json={'username':'admin','email':'admin@test.com','password':'admin123'})
    
    conn = sqlite3.connect('career_platform.db')
    conn.execute("UPDATE users SET role='ADMIN' WHERE id=1")
    
    now = datetime.datetime.now().isoformat()
    conn.execute('INSERT INTO agents VALUES (1,"政策解读专员","policy_analyst","deepseek-chat",\'["query_career_data"]\',"active","你是就业政策专家",0.7,?,?,?)', (now,now,now))
    conn.execute('INSERT INTO agents VALUES (2,"数据分析员","data_analyst","deepseek-chat",\'["query_career_data"]\',"active","你分析市场数据",0.7,?,?,?)', (now,now,now))
    conn.execute('INSERT INTO agents VALUES (3,"安全审核员","safety_auditor","deepseek-chat",\'["analyze_message_safety"]\',"active","你审核内容安全",0.5,?,?,?)', (now,now,now))
    conn.execute('INSERT INTO data_sources (name,url,scraper_type,frequency,status,selector_config,headers,created_at) VALUES ("四川省教育厅","https://edu.sc.gov.cn/","static","daily","active","{}","{}",?)', (now,))
    conn.execute('INSERT INTO data_sources (name,url,scraper_type,frequency,status,selector_config,headers,created_at) VALUES ("人社部","https://mohrss.gov.cn/","static","daily","active","{}","{}",?)', (now,))
    conn.execute('INSERT INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES ("成都前端求职群","成都前端交流","group",\'["成都","前端"]\',1,?)', (now,))
    conn.execute('INSERT INTO chat_rooms (name,description,room_type,tags,is_active,created_at) VALUES ("考研交流群","考研交流","group",\'["考研"]\',1,?)', (now,))
    conn.execute('INSERT INTO chat_room_members (room_id,user_id,joined_at,is_muted) VALUES (1,1,?,0)', (now,))
    conn.commit()
    conn.close()
    print("✅ Seed data ready")

asyncio.run(seed())
PYEOF

# Comprehensive API tests
echo ""
echo "============================================"
echo "   COMPREHENSIVE API TEST SUITE"
echo "============================================"
echo ""

python << 'PYEOF'
import httpx, asyncio, json

async def test():
    base = 'http://localhost:8000'
    passed = 0
    failed = 0
    
    async with httpx.AsyncClient(base_url=base) as c:
        # Helper
        async def check(name, method, path, status=200, body=None, hdrs=None, check_fn=None):
            nonlocal passed, failed
            try:
                headers = hdrs or {}
                if method == 'GET':
                    r = await c.get(path, headers=headers)
                elif method == 'POST':
                    r = await c.post(path, json=body or {}, headers=headers)
                elif method == 'PUT':
                    r = await c.put(path, json=body or {}, headers=headers)
                elif method == 'DELETE':
                    r = await c.delete(path, headers=headers)
                
                if r.status_code != status:
                    print(f"  ❌ {name}: expected {status}, got {r.status_code} — {r.text[:80]}")
                    failed += 1
                else:
                    if check_fn:
                        try:
                            check_fn(r.json())
                        except Exception as e:
                            print(f"  ❌ {name}: check failed — {e}")
                            failed += 1
                            return
                    print(f"  ✅ {name}")
                    passed += 1
            except Exception as e:
                print(f"  ❌ {name}: {e}")
                failed += 1
        
        # === AUTH ===
        await check("Register", "POST", "/api/v1/auth/register", 
            body={"username":"admin","email":"admin2@test.com","password":"admin123","nickname":"管理员"})
        
        # Get token (login with existing user)
        r = await c.post("/api/v1/auth/login", json={"username":"admin","password":"admin123"})
        assert r.status_code == 200, f"Login failed: {r.text}"
        token = r.json()["data"]["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        print(f"  ✅ Login")
        passed += 1
        
        # === DASHBOARD ===
        await check("Dashboard Stats", "GET", "/api/v1/dashboard/stats", hdrs=h)
        
        # === USERS ===
        await check("Users List", "GET", "/api/v1/users", hdrs=h,
            check_fn=lambda d: d.get("data",{}).get("total",0) >= 1)
        
        # === AGENTS ===
        await check("Agents List", "GET", "/api/v1/agents", hdrs=h,
            check_fn=lambda d: len(d.get("data",[])) == 3)
        
        # Talk to agent
        await check("Agent Talk", "POST", "/api/v1/agents/1/talk",
            body={"message":"成都有什么就业政策？"}, hdrs=h,
            check_fn=lambda d: len(d.get("data",{}).get("reply","")) > 0)
        
        # === DATA SOURCES ===
        await check("Sources List", "GET", "/api/v1/datacollection/sources", hdrs=h,
            check_fn=lambda d: len(d.get("data",[])) == 2)
        
        # === CHAT ===
        await check("Chat Rooms", "GET", "/api/v1/chat/rooms", hdrs=h,
            check_fn=lambda d: len(d.get("data",[])) == 2)
        
        await check("Room Detail", "GET", "/api/v1/chat/rooms/1", hdrs=h)
        
        await check("Room Messages", "GET", "/api/v1/chat/rooms/1/messages", hdrs=h)
        
        await check("Join Room", "POST", "/api/v1/chat/rooms/2/join", hdrs=h)
        
        # === MODERATION ===
        await check("Moderation Stats", "GET", "/api/v1/moderation/stats", hdrs=h)
        
        await check("Pending Records", "GET", "/api/v1/moderation/records/pending", hdrs=h)
        
        # === SUMMARY ===
        print(f"\n{'='*44}")
        print(f"   RESULTS: {passed} passed, {failed} failed, {passed+failed} total")
        print(f"{'='*44}")
        if failed > 0:
            exit(1)

asyncio.run(test())
PYEOF
