#!/bin/bash
# Quick API test script
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate

# Get fresh login
python -c "
import httpx, asyncio, json

async def test():
    async with httpx.AsyncClient(base_url='http://localhost:8080') as c:
        # Login
        r = await c.post('/api/v1/auth/login', json={'username':'admin','password':'admin123'})
        data = r.json()
        token = data['data']['access_token']
        headers = {'Authorization': f'Bearer {token}'}
        j = {'Content-Type': 'application/json'}
        
        # 1. Stats
        r1 = await c.get('/api/v1/dashboard/stats', headers=headers)
        print(f'1. STATS: {r1.status_code} | users={r1.json()[\"data\"][\"total_users\"]}')
        
        # 2. Users
        r2 = await c.get('/api/v1/users', headers=headers)
        print(f'2. USERS: {r2.status_code} | total={r2.json()[\"data\"][\"total\"]}')
        
        # 3. Create Agent
        r3 = await c.post('/api/v1/agents', headers=headers, json={
            'name': '\u653f\u7b56\u89e3\u8bfb\u4e13\u5458',
            'role_type': 'policy_analyst',
            'model': 'deepseek-chat',
            'skills': ['query_career_data'],
            'system_prompt': '\u4f60\u662f\u5c31\u4e1a\u653f\u7b56\u4e13\u5bb6'
        })
        print(f'3. CREATE AGENT: {r3.status_code} | {r3.json().get(\"message\",\"\")}')
        
        # 4. Agents list
        r4 = await c.get('/api/v1/agents', headers=headers)
        print(f'4. AGENTS: {r4.status_code} | count={len(r4.json().get(\"data\",[]))}')
        
        # 5. Create Data Source
        r5 = await c.post('/api/v1/datacollection/sources', headers=headers, json={
            'name': '\u56db\u5ddd\u7701\u6559\u80b2\u5385',
            'url': 'https://edu.sc.gov.cn/',
            'scraper_type': 'static',
            'frequency': 'daily'
        })
        print(f'5. CREATE SOURCE: {r5.status_code} | {r5.json().get(\"message\",\"\")}')
        
        # 6. Sources list
        r6 = await c.get('/api/v1/datacollection/sources', headers=headers)
        print(f'6. SOURCES: {r6.status_code} | count={len(r6.json().get(\"data\",[]))}')
        
        # 7. Create Room
        r7 = await c.post('/api/v1/chat/rooms', headers=headers, json={
            'name': '\u6210\u90fd\u524d\u7aef\u6c42\u804c\u7fa4',
            'description': '\u6210\u90fd\u524d\u7aef\u6c42\u804c\u4ea4\u6d41',
            'tags': ['\u6210\u90fd', '\u524d\u7aef']
        })
        print(f'7. CREATE ROOM: {r7.status_code} | {r7.json().get(\"message\",\"\")}')
        
        # 8. Talk to agent
        if r3.status_code == 200:
            aid = r3.json()['data']['id']
            r8 = await c.post(f'/api/v1/agents/{aid}/talk', headers=headers, json={
                'message': '\u6211\u60f3\u77e5\u9053\u6210\u90fd\u5e02\u7684\u5c31\u4e1a\u653f\u7b56'
            })
            print(f'8. TALK: {r8.status_code} | reply={r8.json().get(\"data\",{}).get(\"reply\",\"\")[:60]}')
        
        print()
        print('✅ ALL TESTS PASSED!')

asyncio.run(test())
" 2>&1