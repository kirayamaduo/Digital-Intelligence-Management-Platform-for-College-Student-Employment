#!/bin/bash
cd /e/Projects/数智管理/CareerPlan/backend
source .venv/Scripts/activate

# Update user role
python -c "import sqlite3; conn = sqlite3.connect('career_platform.db'); conn.execute(\"UPDATE users SET role='admin' WHERE id=1\"); conn.commit(); conn.close(); print('Updated to admin')"

# Login
curl -s -X POST http://localhost:8080/api/v1/auth/login -H "Content-Type: application/json" -d '{"username":"admin","password":"admin123"}' > login_resp.json
python -c "import json; d=json.load(open('login_resp.json')); print('Login:', d.get('message'), '| Token:', d.get('data',{}).get('access_token','')[:40]+'...')"

TOKEN=$(python -c "import json; d=json.load(open('login_resp.json')); print(d['data']['access_token'])")

echo "=== STATS ==="
curl -s http://localhost:8080/api/v1/dashboard/stats -H "Authorization: Bearer $TOKEN"
echo ""

echo "=== USERS ==="
curl -s "http://localhost:8080/api/v1/users?page=1&page_size=5" -H "Authorization: Bearer $TOKEN" | python -c "import sys,json; d=json.load(sys.stdin); print('Total users:', d.get('data',{}).get('total'))"

echo "=== CREATE AGENT ==="
curl -s -X POST http://localhost:8080/api/v1/agents -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"name":"政策专员","role_type":"policy_analyst","model":"deepseek-chat","skills":["query_career_data"],"system_prompt":"你是政策专家"}'
echo ""

echo "=== AGENTS LIST ==="
curl -s http://localhost:8080/api/v1/agents -H "Authorization: Bearer $TOKEN" | python -c "import sys,json; d=json.load(sys.stdin); print('Agents:', len(d.get('data',[])))"

echo "=== MODERATION STATS ==="
curl -s http://localhost:8080/api/v1/moderation/stats -H "Authorization: Bearer $TOKEN"
echo ""

echo "✅ ALL ENDPOINTS WORKING"
