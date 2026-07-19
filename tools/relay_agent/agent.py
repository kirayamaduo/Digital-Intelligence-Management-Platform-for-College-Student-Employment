"""管理员本机转发助手（Relay Agent）

用途：当服务器直连某些站点在网络层被屏蔽（常见于云主机 IP 段被政府/门户站点屏蔽）时，
后端会把"帮我抓一下这个 URL"的任务发给当前在线的这个脚本。脚本用运行它的这台电脑
（管理员的家庭/办公网络）的真实出口 IP 发起一次普通的 HTTP GET 请求，并把结果传回后端。

设计上的诚实边界（务必如实理解，不要误用）：
- 只做纯 HTTP GET 转发，不执行任意代码，不代理任意流量，不是通用代理/加速服务。
- 只会收到后端已配置的数据源 URL 任务（后端是可信调用方），本脚本仍会做基本的
  URL 协议校验（仅允许 http/https）作为最后一道保险。
- 不在本机启动无头浏览器；对强依赖 JS 渲染的页面，抓回的仍是未渲染的原始 HTML。
- 断线会自动重连（指数退避），助手离线时后端会如实标记为"网络不可达"，不影响其他功能。

使用方法：
1. 在 admin_frontend 设置页的"本机转发助手"卡片生成一个转发令牌（RELAY_TOKEN）。
2. 复制 .env.example 为 .env，填入 RELAY_SERVER_URL 与 RELAY_TOKEN。
3. pip install -r requirements.txt
4. python agent.py
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import ssl
from urllib.parse import urlparse

import httpx
import websockets

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

RELAY_SERVER_URL = os.environ.get("RELAY_SERVER_URL", "").strip()
RELAY_TOKEN = os.environ.get("RELAY_TOKEN", "").strip()
AGENT_NAME = os.environ.get("AGENT_NAME", "").strip() or socket.gethostname()
# 线上 9443 使用 api.careerloop.top 的受信任证书。证书校验默认开启；
# 跳过校验只保留给明确知情的隔离开发环境，绝不能作为生产默认值。
INSECURE_SKIP_VERIFY = os.environ.get("INSECURE_SKIP_VERIFY", "false").strip().lower() == "true"
HEARTBEAT_SECONDS = 25
RECONNECT_MIN_SECONDS = 3
RECONNECT_MAX_SECONDS = 60


def _build_ssl_context() -> ssl.SSLContext | None:
    parsed = urlparse(RELAY_SERVER_URL)
    if parsed.scheme != "wss":
        raise RuntimeError("RELAY_SERVER_URL 必须使用 wss://")
    ctx = ssl.create_default_context()
    if INSECURE_SKIP_VERIFY:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _handle_fetch(ws, task: dict) -> None:
    request_id = task.get("request_id")
    url = str(task.get("url") or "")
    headers = task.get("headers") or {}
    cookies = task.get("cookies") or {}
    timeout = float(task.get("timeout") or 20)

    result: dict = {"type": "fetch_result", "request_id": request_id}
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        result["error"] = f"拒绝转发：不支持的URL协议 ({parsed.scheme or '空'})"
        await ws.send(json.dumps(result))
        return

    print(f"[fetch] {url}")
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers, cookies=cookies)
            resp.encoding = resp.encoding or "utf-8"
            result.update({
                "status_code": resp.status_code,
                "headers": dict(resp.headers),
                "text": resp.text,
            })
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        print(f"[fetch] failed: {result['error']}")
    await ws.send(json.dumps(result))


async def _run_once() -> None:
    ssl_context = _build_ssl_context()
    active_fetches: dict[str, asyncio.Task] = {}

    def finish_fetch(request_id: str, task: asyncio.Task) -> None:
        if active_fetches.get(request_id) is task:
            active_fetches.pop(request_id, None)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            print(f"[fetch] task failed: {type(exc).__name__}: {str(exc)[:200]}")

    try:
        async with websockets.connect(RELAY_SERVER_URL, ssl=ssl_context, max_size=20 * 1024 * 1024) as ws:
            await ws.send(json.dumps({"type": "auth", "token": RELAY_TOKEN, "agent_name": AGENT_NAME}))
            ack_raw = await ws.recv()
            ack = json.loads(ack_raw)
            if ack.get("type") != "auth_ok":
                raise RuntimeError(f"认证失败：{ack.get('message') or ack}（请检查令牌是否已在设置页被重置）")
            print(f"[auth] 已连接，助手名：{AGENT_NAME}")

            while True:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    await ws.send(json.dumps({"type": "ping"}))
                    continue
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                msg_type = data.get("type")
                if msg_type == "fetch":
                    request_id = str(data.get("request_id") or "")
                    if not request_id or request_id in active_fetches:
                        continue
                    task = asyncio.create_task(
                        _handle_fetch(ws, data),
                        name=f"relay-fetch-{request_id[:12]}",
                    )
                    active_fetches[request_id] = task
                    task.add_done_callback(
                        lambda done, rid=request_id: finish_fetch(rid, done)
                    )
                elif msg_type == "error":
                    print(f"[server] {data.get('message')}")
    finally:
        # A reconnect gets a new WebSocket. Never leave work from the previous
        # connection running and attempting to write into a stale socket.
        tasks = list(active_fetches.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        active_fetches.clear()


async def main() -> None:
    if not RELAY_SERVER_URL or not RELAY_TOKEN:
        print("请先配置 .env 中的 RELAY_SERVER_URL 与 RELAY_TOKEN（参考 .env.example）")
        return

    backoff = RECONNECT_MIN_SECONDS
    while True:
        try:
            await _run_once()
            backoff = RECONNECT_MIN_SECONDS
        except (websockets.exceptions.ConnectionClosed, OSError) as exc:
            print(f"[conn] 连接断开：{exc}，{backoff}秒后重连")
        except Exception as exc:  # noqa: BLE001
            print(f"[conn] 异常：{exc}，{backoff}秒后重连")
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, RECONNECT_MAX_SECONDS)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n已停止")
