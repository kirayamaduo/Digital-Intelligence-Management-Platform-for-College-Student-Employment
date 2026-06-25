#!/bin/bash
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate
export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"

rm -f career_platform.db
python -m uvicorn app.main:app --host 0.0.0.0 --port 9091 &
sleep 5

python << 'PYEOF'
import httpx, asyncio, sqlite3

async def test():
    async with httpx.AsyncClient(base_url='http://localhost:9091') as c:
        # Register
        r = await c.post('/api/v1/auth/register', json={'username':'admin','email':'admin@test.com','password':'admin123'})
        assert r.status_code == 200, f'Register: {r.status_code} {r.text}'
        
        # Fix role 
        conn = sqlite3.connect('career_platform.db')
        conn.execute("UPDATE users SET role='ADMIN' WHERE id=1")
        conn.commit()
        conn.close()
        
        # Login
        r = await c.post('/api/v1/auth/login', json={'username':'admin','password':'admin123'})
        assert r.status_code == 200, f'Login: {r.status_code}'
        token = r.json()['data']['access_token']
        h = {'Authorization': f'Bearer {token}'}
        print('1. ✅ AUTH OK')
        
        # Test ALL key endpoints
        tests = [
            ('GET', '/api/v1/dashboard/stats'),
            ('GET', '/api/v1/users'),
            ('POST', '/api/v1/agents', {'name':'ai','role_type':'policy_analyst','model':'deepseek-chat','skills':['qc'],'system_prompt':'你是专家'}),
            ('GET', '/api/v1/agents'),
            ('POST', '/api/v1/datacollection/sources', {'name':'src','url':'https://mock.com','scraper_type':'static','frequency':'daily'}),
            ('GET', '/api/v1/datacollection/sources'),
            ('POST', '/api/v1/chat/rooms', {'name':'room1','description':'desc','tags':['a']}),
            ('GET', '/api/v1/chat/rooms'),
            ('GET', '/api/v1/moderation/stats'),
        ]
        
        for i, t in enumerate(tests):
            method, path = t[0], t[1]
            body = t[2] if len(t) > 2 else None
            if method == 'GET':
                r = await c.get(path, headers=h)
            else:
                r = await c.post(path, headers=h, json=body or {})
            assert r.status_code in (200, 201), f'Test {i+1} {method} {path}: {r.status_code} {r.text[:100]}'
            print(f'{i+2}. ✅ {method} {path}')
        
        print('\n🎉 ALL 10 TESTS PASSED!')
        print(f'🌐 Backend: http://localhost:9091')
        print(f'📖 Docs:    http://localhost:9091/docs')

asyncio.run(test())
PYEOF

kill %1 2>/dev/null
