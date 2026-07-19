"""在本地 GPU 机器（如 Windows + RTX 4050）上运行的离线批处理脚本。

作用：
    1. 用管理员账号登录云端服务器，拉取"待计算真实语义向量"的文本
       （同学画像 + 讨论群标签，来自 /api/v1/admin/vectors/pending）
    2. 调用本机 Ollama 的 embedding 模型（默认 bge-m3）就地计算向量
    3. 把结果批量写回服务器（/api/v1/admin/vectors/upsert）

不需要一直挂着——想更新推荐效果时开一次机、跑一次这个脚本、看到
"完成"就可以关机了。服务器会持续用这批已经算好的向量提供推荐服务。

用法示例（Windows PowerShell / cmd）：
    pip install requests
    python gpu_embed_export.py ^
        --api-base http://43.138.240.228:9178 ^
        --username admin --password "$env:CAREER_ADMIN_PASSWORD" ^
        --ollama-base http://localhost:11434 --model bge-m3

首次使用前，先在本机装好 Ollama 并拉取模型：
    ollama pull bge-m3
"""
from __future__ import annotations

import argparse
import sys
import time

try:
    import requests
except ImportError:  # pragma: no cover
    print("缺少 requests 库，请先运行：pip install requests")
    sys.exit(1)


def login(api_base: str, username: str, password: str) -> str:
    resp = requests.post(
        f"{api_base}/api/v1/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") not in (200, None) or not data.get("data", {}).get("access_token"):
        raise RuntimeError(f"登录失败：{data}")
    return data["data"]["access_token"]


def fetch_pending(api_base: str, token: str, ref_type: str, force: bool, limit: int) -> list[dict]:
    resp = requests.get(
        f"{api_base}/api/v1/admin/vectors/pending",
        params={"ref_type": ref_type, "force": str(force).lower(), "limit": limit},
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    return (data.get("data") or {}).get("items", [])


def embed_one(ollama_base: str, model: str, text: str) -> list[float] | None:
    """调用 Ollama 的 OpenAI 兼容 embeddings 接口。"""
    try:
        resp = requests.post(
            f"{ollama_base.rstrip('/')}/v1/embeddings",
            json={"model": model, "input": text},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        emb = (data.get("data") or [{}])[0].get("embedding")
        return [float(x) for x in emb] if emb else None
    except Exception as exc:  # noqa: BLE001
        print(f"  [跳过] embedding 失败：{exc}")
        return None


def push_batch(api_base: str, token: str, items: list[dict]) -> int:
    resp = requests.post(
        f"{api_base}/api/v1/admin/vectors/upsert",
        json={"items": items},
        headers={"Authorization": f"Bearer {token}"},
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return (data.get("data") or {}).get("upserted", 0)


def check_ollama(ollama_base: str, model: str) -> None:
    try:
        resp = requests.get(f"{ollama_base.rstrip('/')}/api/tags", timeout=5)
        resp.raise_for_status()
        names = [m.get("name", "") for m in resp.json().get("models", [])]
        if not any(model in n for n in names):
            print(f"[警告] 本机 Ollama 里没看到模型 {model}，先执行：ollama pull {model}")
    except Exception as exc:  # noqa: BLE001
        print(f"[警告] 连不上本机 Ollama（{ollama_base}）：{exc}\n请先安装并启动 Ollama：https://ollama.com")


def run_ref_type(
    api_base: str,
    token: str,
    ref_type: str,
    ollama_base: str,
    model: str,
    force: bool,
    limit: int,
    push_batch_size: int,
) -> None:
    print(f"\n==> 拉取待处理数据：ref_type={ref_type}")
    items = fetch_pending(api_base, token, ref_type, force, limit)
    total = len(items)
    print(f"    待计算 {total} 条")
    if not total:
        return

    backend_tag = f"ollama:{model}"
    buffer: list[dict] = []
    done = 0
    t0 = time.time()
    for item in items:
        vector = embed_one(ollama_base, model, item["text"])
        if vector is None:
            continue
        buffer.append(
            {
                "ref_type": item["ref_type"],
                "ref_id": item["ref_id"],
                "vector": vector,
                "backend": backend_tag,
            }
        )
        if len(buffer) >= push_batch_size:
            done += push_batch(api_base, token, buffer)
            print(f"    已写回 {done}/{total} ...")
            buffer = []
    if buffer:
        done += push_batch(api_base, token, buffer)
    elapsed = time.time() - t0
    print(f"    完成：{ref_type} 共写回 {done}/{total} 条，耗时 {elapsed:.1f}s")


def main() -> None:
    parser = argparse.ArgumentParser(description="本地 GPU 批量计算推荐语义向量并写回服务器")
    parser.add_argument("--api-base", required=True, help="如 http://43.138.240.228:9178")
    parser.add_argument("--username", required=True, help="管理员账号")
    parser.add_argument("--password", required=True, help="管理员密码")
    parser.add_argument("--ollama-base", default="http://localhost:11434", help="本机 Ollama 地址")
    parser.add_argument("--model", default="bge-m3", help="embedding 模型名（ollama pull 过的）")
    parser.add_argument("--ref-types", default="user,room", help="逗号分隔：user,room")
    parser.add_argument("--force", action="store_true", help="忽略已有语义向量，全部重新计算")
    parser.add_argument("--limit", type=int, default=1000, help="单个 ref_type 最多处理多少条")
    parser.add_argument("--push-batch-size", type=int, default=30, help="每次写回服务器的批大小")
    args = parser.parse_args()

    check_ollama(args.ollama_base, args.model)

    print(f"==> 登录 {args.api_base} ...")
    token = login(args.api_base, args.username, args.password)
    print("    登录成功")

    for ref_type in [t.strip() for t in args.ref_types.split(",") if t.strip()]:
        run_ref_type(
            args.api_base,
            token,
            ref_type,
            args.ollama_base,
            args.model,
            args.force,
            args.limit,
            args.push_batch_size,
        )

    print("\n全部完成，现在可以关机了；服务器会持续用这批向量提供推荐服务。")
    print("下次画像/群组有较多更新后，再开机跑一遍即可（不加 --force 只补算新增/未算过的）。")


if __name__ == "__main__":
    main()
