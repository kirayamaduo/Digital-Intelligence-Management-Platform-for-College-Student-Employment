#!/bin/bash
# Final API verification script
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate
export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"

# Clean start
rm -f career_platform.db
python -m uvicorn app.main:app --host 0.0.0.0 --port 9090 &
SERVER_PID=$!
sleep 5

# Run tests
python << 'PYEOF'
import httpx, asyncio, sqlite3

async def test():
    async with httpx.AsyncClient(base_url='http://localhost:9090') as c:
        # Register
        r = await c.post('/api/v1/auth/register', json={'username':'admin','email':'admin@test.com','password':'admin123'})
        assert r.status_code == 200, f'Register: {r.text}'
        
        # Fix role
        conn = sqlite3.connect('career_platform.db')
        conn.execute("UPDATE users SET role='ADMIN' WHERE id=1")
        conn.commit()
        conn.close()
        
        # Login
        r = await c.post('/api/v1/auth/login', json={'username':'admin','password':'admin123'})
        assert r.status_code == 200
        token = r.json()['data']['access_token']
        h = {'Authorization': f'Bearer {token}'}
        print('1. ✅ AUTH')
        
        # Dashboard
        r = await c.get('/api/v1/dashboard/stats', headers=h)
        assert r.status_code == 200
        print(f'2. ✅ DASHBOARD ({r.json()["data"]["total_users"]} users)')
        
        # Users
        r = await c.get('/api/v1/users', headers=h)
        assert r.status_code == 200
        print(f'3. ✅ USERS ({r.json()["data"]["total"]} user)')
        
        # Agent
        r = await c.post('/api/v1/agents', headers=h, json={
            'name':'政策专员','role_type':'policy_analyst',
            'model':'deepseek-chat','skills':['query_career_data'],
            'system_prompt':'你是就业政策专家'
        })
        assert r.status_code == 200
        aid = r.json()['data']['id']
        print(f'4. ✅ AGENT (id={aid})')
        
        # Talk
        r = await c.post(f'/api/v1/agents/{aid}/talk', headers=h, json={'message':'成都有什么政策？'})
        assert r.status_code == 200
        print(f'5. ✅ AGENT TALK')
        
        # Data Source
        r = await c.post('/api/v1/datacollection/sources', headers=h, json={
            'name':'四川省教育厅','url':'https://edu.sc.gov.cn/',
            'scraper_type':'static','frequency':'daily'
        })
        assert r.status_code == 200
        print(f'6. ✅ DATA SOURCE')
        
        # Chat Room
        r = await c.post('/api/v1/chat/rooms', headers=h, json={
            'name':'成都求职群','description':'求职交流','tags':['成都']
        })
        assert r.status_code == 200
        print(f'7. ✅ CHAT ROOM')
        
        # Moderation
        r = await c.get('/api/v1/moderation/stats', headers=h)
        assert r.status_code == 200
        print(f'8. ✅ MODERATION STATS')
        
        print('\n🎉 ALL 8 TESTS PASSED!')
        print(f'🌐 API: http://localhost:9090')
        print(f'📖 Docs: http://localhost:9090/docs')

asyncio.run(test())
PYEOF

# Clean up
kill $SERVER_PID 2>/dev/null
