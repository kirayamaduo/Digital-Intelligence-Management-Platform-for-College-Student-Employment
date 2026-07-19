import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证 seed.py 产出的库能否正常登录/读资料（读取 DATABASE_URL 指向的库）。"""
import os, sys

admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
admin_password = os.environ.get("SEED_ADMIN_PASSWORD")
demo_username = os.environ.get("SEED_DEMO_USERNAME", "zhangsan")
demo_password = os.environ.get("SEED_DEMO_PASSWORD")
if not admin_password or not demo_password:
    print("[SKIP] 需显式设置 SEED_ADMIN_PASSWORD 与 SEED_DEMO_PASSWORD")
    sys.exit(0)

from fastapi.testclient import TestClient
from app.main import app

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

with TestClient(app) as c:
    la = c.post("/api/v1/auth/login", json={"username": admin_username, "password": admin_password}).json()
    ck("admin 登录", la.get("code") == 200, la.get("message"))
    if la.get("code") == 200:
        h = {"Authorization": f"Bearer {la['data']['access_token']}"}
        ck("admin role=admin", la["data"].get("role") == "admin", str(la["data"].get("role")))
        me = c.get("/api/v1/auth/me", headers=h).json()
        ck("admin /auth/me 200", me.get("code") == 200, str(me)[:120])
        if me.get("code") == 200:
            ck("is_verified 字段正常", "is_verified" in me["data"], str(me["data"].get("is_verified")))
        ck("chat/rooms 可读", c.get("/api/v1/chat/rooms", headers=h).json().get("code") == 200)
        jb = c.get("/api/v1/portal/jobs", headers=h).json()
        ck("portal/jobs 可读", jb.get("code") == 200, f"total={jb.get('data',{}).get('total')}")
        ag = c.get("/api/v1/agents", headers=h).json()
        ck("agents 可读", ag.get("code") == 200, f"count={len(ag.get('data') or [])}")

    lz = c.post("/api/v1/auth/login", json={"username": demo_username, "password": demo_password}).json()
    ck("普通用户登录", lz.get("code") == 200, lz.get("message"))
    if lz.get("code") == 200:
        hz = {"Authorization": f"Bearer {lz['data']['access_token']}"}
        mz = c.get("/api/v1/auth/me", headers=hz).json()
        ck("普通用户 /auth/me 200", mz.get("code") == 200, str(mz)[:120])

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
sys.exit(0 if p == len(results) else 1)
