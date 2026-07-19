import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证：系统设置持久化 + provider/模型动态解析 + 管理端接口 + demo 回退。"""
import os, sys, asyncio
DB = os.path.join(os.path.dirname(__file__), "_model_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ["DEBUG"] = "false"
os.environ["SECRET_KEY"] = "model-config-only-key-0123456789abcdef0123456789abcdef"
# 确保无 key 环境（验证 demo 回退与 key 状态）
os.environ.pop("DEEPSEEK_API_KEY", None)
os.environ.pop("KIMI_API_KEY", None)

from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.core import runtime_settings
from app.ai.llm_service import llm_service
from app.models.models import User, UserRole, UserStatus
from app.core.security import hash_password

results = []
TEST_ADMIN_PASSWORD = "model-config-only-admin-password"
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

with TestClient(app) as tc:
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)

    async def mkadmin():
        async with async_session_factory() as s:
            s.add(User(username="admin", email="a@a.com", hashed_password=hash_password(TEST_ADMIN_PASSWORD),
                       nickname="A", role=UserRole.ADMIN, status=UserStatus.ACTIVE, is_verified=True))
            await s.commit()
    loop.run_until_complete(mkadmin())

    la = tc.post("/api/v1/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD}).json()
    h = {"Authorization": f"Bearer {la['data']['access_token']}"}

    g = tc.get("/api/v1/admin/settings", headers=h).json()["data"]
    ck("默认 provider=deepseek", g.get("api_provider") == "deepseek", str(g.get("api_provider")))
    ck("返回 key 状态字段", "deepseek_key_set" in g and "kimi_key_set" in g, f"ds={g.get('deepseek_key_set')} kimi={g.get('kimi_key_set')}")

    tc.put("/api/v1/admin/settings", json={"settings": {"api_provider": "kimi", "api_model": ""}}, headers=h)
    g2 = tc.get("/api/v1/admin/settings", headers=h).json()["data"]
    ck("切换并读取 provider=kimi", g2.get("api_provider") == "kimi", str(g2.get("api_provider")))

    # provider/模型解析
    ck("active provider=kimi", llm_service._active_provider(None) == "kimi")
    ck("kimi 默认模型", llm_service._resolve_model("kimi", None) == "moonshot-v1-8k", llm_service._resolve_model("kimi", None))
    ck("跨provider模型回退", llm_service._resolve_model("kimi", "deepseek-chat") == "moonshot-v1-8k")
    ck("同provider模型保留", llm_service._resolve_model("deepseek", "deepseek-coder") == "deepseek-coder")

    # 持久化：清缓存后从 DB 重新载入（模拟重启）
    runtime_settings._cache.clear(); runtime_settings._cache.update(runtime_settings.DEFAULTS)
    loop.run_until_complete(runtime_settings.load(async_session_factory))
    ck("重启后仍为 kimi（已持久化）", runtime_settings.get("api_provider") == "kimi", runtime_settings.get("api_provider"))

    # 无 key 时 demo 回退（不报错）
    reply = loop.run_until_complete(llm_service.chat([{"role": "user", "content": "你好"}], provider="kimi"))
    ck("无key时demo回退不报错", isinstance(reply, str) and len(reply) > 0 and not reply.startswith("AI服务"), reply[:30])

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
sys.exit(0 if p == len(results) else 1)
