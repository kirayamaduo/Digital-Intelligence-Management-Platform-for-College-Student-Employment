"""AI大模型服务 - LLM分发层"""
from typing import Any, AsyncIterator, Optional
import asyncio
import time
import httpx
import json
from ..core.config import settings


class LLMService:
    """LLM服务分发器 - 支持多模型提供商路由（含 Ollama 本地大模型）"""

    INVALID_KEYS = frozenset({"your-key-here", "sk-your-key", "", "none"})

    def __init__(self):
        # Ollama Embeddings 短期熔断：服务不在线时避免每个知识切片都重复等待一次网络超时
        # （知识库重建可能有几百个切片，逐个等 30s 会直接把重建请求拖到前端/网关超时）。
        self._ollama_embed_offline_until: float = 0.0
        self.providers = {
            "deepseek": {
                "api_key": settings.DEEPSEEK_API_KEY or "",
                "base_url": settings.DEEPSEEK_API_BASE,
                "model": "deepseek-chat",
                "local": False,
            },
            "kimi": {
                "api_key": settings.KIMI_API_KEY or "",
                "base_url": "https://api.moonshot.cn/v1",
                "model": "moonshot-v1-8k",
                "local": False,
            },
            "ollama": {
                "api_key": "ollama",
                "base_url": settings.OLLAMA_BASE_URL.rstrip("/"),
                "model": settings.OLLAMA_MODEL,
                "local": True,
            },
        }

    PROVIDER_MODELS = {
        "deepseek": ("deepseek-chat", ("deepseek",)),
        "kimi": ("moonshot-v1-8k", ("moonshot", "kimi")),
        "ollama": (settings.OLLAMA_MODEL, ("qwen", "deepseek", "llama", "mistral", "gemma", "nomic", "phi")),
    }

    def _active_provider(self, provider: Optional[str] = None) -> str:
        if provider:
            return provider
        try:
            from ..core import runtime_settings
            p = runtime_settings.get("api_provider") or "deepseek"
        except Exception:
            p = "deepseek"
        return p if p in self.providers else "deepseek"

    def _resolve_model(self, prov: str, model: Optional[str]) -> str:
        default, prefixes = self.PROVIDER_MODELS.get(prov, ("deepseek-chat", ("deepseek",)))
        if model and any(model.startswith(px) or px in model for px in prefixes):
            return model
        try:
            from ..core import runtime_settings
            sm = runtime_settings.get("api_model")
            sp = runtime_settings.get("api_provider")
            if sm and sp == prov:
                return sm
        except Exception:
            pass
        return default

    def _cloud_key_valid(self, api_key: str) -> bool:
        return bool(api_key) and api_key not in self.INVALID_KEYS

    def is_provider_ready(self, provider: Optional[str] = None) -> bool:
        """当前 provider 是否可用（云端需 Key，Ollama 仅需服务可达）。"""
        prov = self._active_provider(provider)
        config = self.providers.get(prov)
        if not config:
            return False
        if config.get("local"):
            return True
        return self._cloud_key_valid(config.get("api_key", ""))

    async def check_ollama_status(self) -> dict:
        """检测 Ollama 本地服务是否在线，并返回已安装模型列表。"""
        base = settings.OLLAMA_BASE_URL.rstrip("/")
        native_base = base.replace("/v1", "") if base.endswith("/v1") else base
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{native_base}/api/tags")
                if resp.status_code != 200:
                    return {"online": False, "models": [], "error": f"HTTP {resp.status_code}"}
                data = resp.json()
                models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                return {"online": True, "models": models, "base_url": settings.OLLAMA_BASE_URL}
        except Exception as exc:
            return {"online": False, "models": [], "error": str(exc)[:200]}

    async def embed_text(self, text: str, model: Optional[str] = None) -> list[float]:
        """调用 Ollama OpenAI 兼容 Embeddings 接口；失败时返回空列表。

        带短期熔断：一旦探测到 Ollama 不在线，60s 内直接跳过网络请求（回退哈希向量），
        避免批量重建知识库时对着不在线的服务逐条切片等超时，拖垮整个重建请求。
        """
        embed_model = model or settings.OLLAMA_EMBEDDING_MODEL
        if not embed_model:
            return []
        now = time.monotonic()
        if now < self._ollama_embed_offline_until:
            return []
        base = settings.OLLAMA_BASE_URL.rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                resp = await client.post(
                    f"{base}/embeddings",
                    json={"model": embed_model, "input": text},
                )
                if resp.status_code != 200:
                    self._ollama_embed_offline_until = time.monotonic() + 60
                    return []
                data = resp.json()
                emb = data.get("data", [{}])[0].get("embedding")
                return [float(x) for x in emb] if emb else []
        except Exception:
            self._ollama_embed_offline_until = time.monotonic() + 60
            return []

    def _demo_response(self, messages: list[dict]) -> str:
        user_msg = messages[-1]["content"] if messages else ""
        demo_responses = {
            "政策": "根据最新政策，2025届高校毕业生就业形势总体稳定。国家出台了一系列促就业措施，包括：\n1. 扩大基层就业空间\n2. 支持灵活就业\n3. 鼓励创新创业\n4. 开展就业见习计划\n建议您关注本地人社部门发布的最新通知。",
            "前端": "前端开发岗位在成都地区需求旺盛，平均薪资约10-15K/月。\n技能要求：\n• Vue.js/React 框架熟练\n• 移动端适配经验\n• 良好的工程化思维\n建议关注本地招聘会和技术社区活动。",
            "考研": "2025年全国硕士研究生报名人数约438万。\n备考建议：\n1. 制定合理的学习计划\n2. 注重真题训练\n3. 关注目标院校的招生简章\n4. 合理规划各科目时间分配",
        }
        for keyword, response in demo_responses.items():
            if keyword in user_msg:
                return response
        return (
            f"你好！我是AI助手。关于「{user_msg[:30]}」的问题，"
            "建议您可以：\n1. 在我的知识库中搜索相关信息\n"
            "2. 查看平台采集的最新政策文章\n"
            "3. 加入相关讨论群与其他同学交流\n\n"
            "提示：配置 API Key 或启动 Ollama 本地模型后可获得更精准的回答"
        )

    async def _yield_text(self, text: str, chunk_size: int = 12) -> AsyncIterator[str]:
        for idx in range(0, len(text or ""), chunk_size):
            await asyncio.sleep(0.015)
            yield text[idx: idx + chunk_size]

    async def chat(
        self,
        messages: list[dict],
        provider: Optional[str] = None,
        temperature: float = 0.7,
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None,
        source: Optional[str] = None,
    ) -> str:
        provider = self._active_provider(provider)
        config = self.providers.get(provider)
        if not config:
            return f"暂不支持该模型: {provider}"
        use_model = self._resolve_model(provider, model)
        call_source = source
        is_local = config.get("local", False)

        if not is_local and not self._cloud_key_valid(config["api_key"]):
            return self._demo_response(messages)

        request_body = {
            "model": use_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools and not is_local:
            request_body["tools"] = tools
            request_body["tool_choice"] = "auto"

        headers = {"Content-Type": "application/json"}
        if not is_local:
            headers["Authorization"] = f"Bearer {config['api_key']}"

        last_err = ""
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=60 if is_local else 30) as client:
                    resp = await client.post(
                        f"{config['base_url']}/chat/completions",
                        headers=headers,
                        json=request_body,
                    )
                    data = resp.json()
            except httpx.TimeoutException:
                last_err = "请求超时"
                await asyncio.sleep(1.2 * (attempt + 1))
                continue
            except Exception as e:  # noqa: BLE001
                if is_local:
                    return (
                        f"Ollama 本地服务不可用（{config['base_url']}）。"
                        f"请先安装并运行 Ollama，再执行 `ollama pull {use_model}`。错误: {e}"
                    )
                return f"AI服务调用失败: {str(e)}"

            if "choices" in data and data["choices"]:
                choice = data["choices"][0]
                if not is_local:
                    await self._track_usage(provider, use_model, data.get("usage"), call_source)
                if choice.get("finish_reason") == "tool_calls" and choice["message"].get("tool_calls"):
                    return await self._handle_tool_calls(
                        choice["message"], messages, config, temperature, tools, use_model, provider, call_source,
                    )
                return choice["message"]["content"]

            err = data.get("error") if isinstance(data, dict) else None
            last_err = (err.get("message") if isinstance(err, dict) else (err or data))
            last_err = str(last_err)[:240]
            status = getattr(resp, "status_code", 0)
            if status == 429 or any(k in last_err.lower() for k in ("rate", "limit", "too many", "concurren", "429")):
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            break

        if is_local:
            return (
                f"Ollama 模型 {use_model} 调用失败。请确认已执行 `ollama pull {use_model}`。"
                f" 详情: {last_err}"
            )
        return f"AI服务({provider}/{use_model})返回异常: {last_err}"

    async def stream_chat(
        self,
        messages: list[dict],
        provider: Optional[str] = None,
        temperature: float = 0.7,
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None,
        source: Optional[str] = None,
        emit_tool_events: bool = False,
    ) -> AsyncIterator[str]:
        """OpenAI-compatible streaming chat.

        Supports one tool-call round for cloud providers, then streams the final
        answer. Demo mode and unsupported providers still yield chunked text so
        the frontend behavior remains consistent.

        When ``emit_tool_events`` is True, the stream may additionally yield a
        dict event ``{"__stream_event__": "tools", "tools": [...]}`` describing
        the controlled skills that were invoked, so callers can surface a tool
        trace to the user. When False (default) only plain text chunks are
        yielded, keeping every other caller's contract unchanged.
        """
        provider = self._active_provider(provider)
        config = self.providers.get(provider)
        if not config:
            async for chunk in self._yield_text(f"暂不支持该模型: {provider}"):
                yield chunk
            return

        use_model = self._resolve_model(provider, model)
        is_local = config.get("local", False)
        if not is_local and not self._cloud_key_valid(config["api_key"]):
            async for chunk in self._yield_text(self._demo_response(messages)):
                yield chunk
            return

        request_body = {
            "model": use_model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        if tools and not is_local:
            request_body["tools"] = tools
            request_body["tool_choice"] = "auto"

        headers = {"Content-Type": "application/json"}
        if not is_local:
            headers["Authorization"] = f"Bearer {config['api_key']}"

        async for chunk in self._stream_openai_chat(
            config=config,
            provider=provider,
            model=use_model,
            request_body=request_body,
            headers=headers,
            temperature=temperature,
            source=source,
            allow_tool_round=bool(tools and not is_local),
            emit_tool_events=emit_tool_events,
        ):
            yield chunk

    async def _stream_openai_chat(
        self,
        *,
        config: dict,
        provider: str,
        model: str,
        request_body: dict,
        headers: dict,
        temperature: float,
        source: Optional[str],
        allow_tool_round: bool = False,
        emit_tool_events: bool = False,
    ) -> AsyncIterator[str]:
        timeout = 90 if config.get("local") else 45
        tool_calls: dict[int, dict] = {}

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    f"{config['base_url']}/chat/completions",
                    headers=headers,
                    json=request_body,
                ) as resp:
                    if resp.status_code != 200:
                        detail = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
                        async for chunk in self._yield_text(f"AI服务({provider}/{model})返回异常: {detail}"):
                            yield chunk
                        return

                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            data = json.loads(payload)
                        except json.JSONDecodeError:
                            continue
                        choices = data.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield content

                        if allow_tool_round:
                            for call in delta.get("tool_calls") or []:
                                idx = int(call.get("index") or 0)
                                rec = tool_calls.setdefault(idx, {
                                    "id": "",
                                    "type": "function",
                                    "function": {"name": "", "arguments": ""},
                                })
                                if call.get("id"):
                                    rec["id"] += call["id"]
                                if call.get("type"):
                                    rec["type"] = call["type"]
                                fn = call.get("function") or {}
                                if fn.get("name"):
                                    rec["function"]["name"] += fn["name"]
                                if fn.get("arguments"):
                                    rec["function"]["arguments"] += fn["arguments"]
        except httpx.TimeoutException:
            async for chunk in self._yield_text("AI服务请求超时，请稍后再试。"):
                yield chunk
            return
        except Exception as exc:  # noqa: BLE001
            if config.get("local"):
                message = f"Ollama 本地服务不可用（{config['base_url']}）。错误: {exc}"
            else:
                message = f"AI服务调用失败: {str(exc)}"
            async for chunk in self._yield_text(message):
                yield chunk
            return

        if not allow_tool_round or not tool_calls:
            return

        if emit_tool_events:
            pending = []
            for _, call in sorted(tool_calls.items()):
                fn = call.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                pending.append({"name": fn.get("name", ""), "arguments": args})
            if pending:
                yield {"__stream_event__": "tool_pending", "tools": pending}

        tool_messages, tool_traces = await self._execute_stream_tool_calls(tool_calls)
        if emit_tool_events and tool_traces:
            yield {"__stream_event__": "tools", "tools": tool_traces}
        messages = list(request_body.get("messages") or [])
        calls = [
            {
                "id": call.get("id") or f"call_{idx}",
                "type": call.get("type") or "function",
                "function": call.get("function") or {"name": "", "arguments": "{}"},
            }
            for idx, call in sorted(tool_calls.items())
        ]
        messages.append({"role": "assistant", "content": "", "tool_calls": calls})
        messages.extend(tool_messages)
        final_body = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        async for chunk in self._stream_openai_chat(
            config=config,
            provider=provider,
            model=model,
            request_body=final_body,
            headers=headers,
            temperature=temperature,
            source=source,
            allow_tool_round=False,
            emit_tool_events=False,
        ):
            yield chunk

    @staticmethod
    def _summarize_tool_result(result: Any) -> str:
        if isinstance(result, dict):
            for key in ("summary", "analysis", "explanation"):
                value = result.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()[:120]
            if result.get("error"):
                return f"调用失败：{str(result['error'])[:80]}"
            text = json.dumps(result, ensure_ascii=False)
        else:
            text = str(result)
        text = text.strip()
        return text[:120] if text else "已返回结果"

    async def _execute_stream_tool_calls(
        self, tool_calls: dict[int, dict]
    ) -> tuple[list[dict], list[dict]]:
        from ..skills.registry import registry as skill_registry

        out: list[dict] = []
        traces: list[dict] = []
        for idx, tc in sorted(tool_calls.items()):
            fn = tc.get("function") or {}
            fn_name = fn.get("name", "")
            try:
                fn_args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                fn_args = {}
            try:
                result = await skill_registry.execute(fn_name, **fn_args)
                ok = not (isinstance(result, dict) and result.get("error"))
            except Exception as exc:  # noqa: BLE001
                result = {"error": str(exc)[:300]}
                ok = False
            out.append({
                "role": "tool",
                "tool_call_id": tc.get("id") or f"call_{idx}",
                "name": fn_name,
                "content": json.dumps(result, ensure_ascii=False),
            })
            traces.append({
                "name": fn_name,
                "arguments": fn_args,
                "summary": self._summarize_tool_result(result),
                "ok": ok,
            })
        return out, traces

    async def _track_usage(
        self,
        provider: str,
        model: str,
        usage: Optional[dict],
        source: Optional[str],
    ) -> None:
        if not usage:
            return
        try:
            from ..db.database import async_session_factory
            from .request_context import get_user_id, get_origin
            from .usage_service import record_llm_usage

            await record_llm_usage(
                async_session_factory,
                provider=provider,
                model=model,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                source=source or get_origin() or "api",
                user_id=get_user_id(),
            )
        except Exception as exc:
            print(f"[llm-usage] log error: {exc}")

    async def _handle_tool_calls(
        self, msg: dict, messages: list[dict], config: dict, temperature: float, tools: list[dict],
        use_model: str = None, provider: str = "deepseek", source: Optional[str] = None,
    ) -> str:
        from ..skills.registry import registry as skill_registry

        messages.append({
            "role": "assistant",
            "content": msg.get("content") or "",
            "tool_calls": msg["tool_calls"],
        })

        for tc in msg["tool_calls"]:
            fn = tc.get("function", {})
            fn_name = fn.get("name", "")
            try:
                fn_args = json.loads(fn.get("arguments", "{}"))
            except json.JSONDecodeError:
                fn_args = {}
            result = await skill_registry.execute(fn_name, **fn_args)
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "name": fn_name,
                "content": json.dumps(result, ensure_ascii=False),
            })

        request_body = {
            "model": use_model or config["model"],
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            request_body["tools"] = tools

        async with httpx.AsyncClient(timeout=30) as client:
            resp2 = await client.post(
                f"{config['base_url']}/chat/completions",
                headers={
                    "Authorization": f"Bearer {config['api_key']}",
                    "Content-Type": "application/json",
                },
                json=request_body,
            )
            data2 = resp2.json()
            await self._track_usage(provider, use_model or config["model"], data2.get("usage"), source)
            if "choices" not in data2 or not data2["choices"]:
                return msg.get("content") or "（工具调用后未获得有效回复）"
            return data2["choices"][0]["message"]["content"]

    async def text_to_sql(self, question: str, schema_info: str) -> str:
        prompt = (
            "你是一个SQL专家。根据以下数据库表结构，将用户的问题转换为SQL查询语句。\n\n"
            f"数据库表结构：\n{schema_info}\n\n"
            "规则：\n"
            "1. 只生成SELECT查询\n"
            "2. 必须添加LIMIT 50限制\n"
            "3. 只能查询上述白名单表\n"
            "4. SQLite 语法\n"
            "5. category 不要用口语分类（如「软件开发」）做精确等号匹配；应 title LIKE 或 category IN 实际枚举值\n"
            "6. 城市用 city LIKE '%城市名%'\n\n"
            f"用户问题：{question}\n\n"
            "只返回SQL语句，不要解释。"
        )
        return await self.chat(
            messages=[{"role": "user", "content": prompt}],
            provider=None,
            temperature=0.1,
            source="query",
        )


llm_service = LLMService()
