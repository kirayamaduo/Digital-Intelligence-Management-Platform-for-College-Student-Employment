#!/bin/bash
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate
export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"
rm -f career_platform.db
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 &

sleep 5

python -c "
import httpx, asyncio, sqlite3

async def test():
    async with httpx.AsyncClient(base_url='http://localhost:8000') as c:
        # 1. Register
        r = await c.post('/api/v1/auth/register', json={'username':'admin','email':'admin@test.com','password':'admin123'})
        assert r.status_code == 200, f'Register failed: {r.text}'
        print('1. ✅ REGISTER')
        
        # Fix role in DB
        conn = sqlite3.connect('career_platform.db')
        conn.execute(\"UPDATE users SET role='ADMIN' WHERE id=1\")
        conn.commit()
        conn.close()
        
        # 2. Login
        r = await c.post('/api/v1/auth/login', json={'username':'admin','password':'admin123'})
        assert r.status_code == 200
        token = r.json()['data']['access_token']
        h = {'Authorization': f'Bearer {token}'}
        print('2. ✅ LOGIN')
        
        # 3. Dashboard
        r = await c.get('/api/v1/dashboard/stats', headers=h)
        assert r.status_code == 200
        print(f'3. ✅ DASHBOARD: {r.json()[\"data\"][\"total_users\"]} users')
        
        # 4. Users list
        r = await c.get('/api/v1/users', headers=h)
        assert r.status_code == 200
        assert r.json()['data']['total'] >= 1
        print(f'4. ✅ USERS: {r.json()[\"data\"][\"total\"]} users')
        
        # 5. Create Agent
        r = await c.post('/api/v1/agents', headers=h, json={
            'name': '政策解读专员', 'role_type': 'policy_analyst',
            'model': 'deepseek-chat', 'skills': ['query_career_data'],
            'system_prompt': '你是就业政策专家'
        })
        assert r.status_code == 200
        agent_id = r.json()['data']['id']
        print(f'5. ✅ CREATE AGENT (id={agent_id})')
        
        # 6. Talk to Agent
        r = await c.post(f'/api/v1/agents/{agent_id}/talk', headers=h, json={'message': '成都有什么就业政策？'})
        print(f'6. ✅ AGENT TALK: {r.json()[\"data\"][\"reply\"][:50]}...')
        
        # 7. Create Data Source
        r = await c.post('/api/v1/datacollection/sources', headers=h, json={
            'name': '四川省教育厅', 'url': 'https://edu.sc.gov.cn/',
            'scraper_type': 'static', 'frequency': 'daily'
        })
        assert r.status_code == 200
        print(f'7. ✅ CREATE DATA SOURCE')
        
        # 8. Create Chat Room
        r = await c.post('/api/v1/chat/rooms', headers=h, json={
            'name': '成都前端求职群', 'description': '成都前端求职交流',
            'tags': ['成都', '前端']
        })
        assert r.status_code == 200
        print(f'8. ✅ CREATE CHAT ROOM')
        
        # 9. Moderation stats
        r = await c.get('/api/v1/moderation/stats', headers=h)
        assert r.status_code == 200
        print(f'9. ✅ MODERATION STATS')
        
        print()
        print('🎉 ALL 9 API TESTS PASSED!')
        print()
        print('Backend running at: http://localhost:8000')
        print('API Docs at:       http://localhost:8000/docs')

asyncio.run(test())
"
