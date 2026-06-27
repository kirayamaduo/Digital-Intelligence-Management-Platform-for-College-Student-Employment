"""AI大模型服务 - LLM分发层"""
from typing import Optional
import asyncio
import httpx
import json
from ..core.config import settings


class LLMService:
    """LLM服务分发器 - 支持多模型提供商路由"""

    def __init__(self):
        self.providers = {
            "deepseek": {
                "api_key": settings.DEEPSEEK_API_KEY or "",
                "base_url": settings.DEEPSEEK_API_BASE,
                "model": "deepseek-chat",
            },
            "kimi": {
                "api_key": settings.KIMI_API_KEY or "",
                "base_url": "https://api.moonshot.cn/v1",
                "model": "moonshot-v1-8k",
            },
        }

    # 各 provider 的默认模型与可识别的模型名前缀
    PROVIDER_MODELS = {
        "deepseek": ("deepseek-chat", ("deepseek",)),
        "kimi": ("moonshot-v1-8k", ("moonshot", "kimi")),
    }

    def _active_provider(self, provider: Optional[str]) -> str:
        """provider 为空时取管理端设置的 active provider。"""
        if provider:
            return provider
        try:
            from ..core import runtime_settings
            p = runtime_settings.get("api_provider") or "deepseek"
        except Exception:
            p = "deepseek"
        return p if p in self.providers else "deepseek"

    def _resolve_model(self, prov: str, model: Optional[str]) -> str:
        """模型解析优先级：显式传入(且与 provider 匹配) > 设置覆盖 > provider 默认。"""
        default, prefixes = self.PROVIDER_MODELS.get(prov, ("deepseek-chat", ("deepseek",)))
        if model and any(model.startswith(px) for px in prefixes):
            return model
        try:
            from ..core import runtime_settings
            sm = runtime_settings.get("api_model")
            sp = runtime_settings.get("api_provider")
            if sm and sp == prov and any(sm.startswith(px) for px in prefixes):
                return sm
        except Exception:
            pass
        return default

    async def chat(
        self,
        messages: list[dict],
        provider: Optional[str] = None,
        temperature: float = 0.7,
        tools: Optional[list[dict]] = None,
        model: Optional[str] = None,
        source: Optional[str] = None,
    ) -> str:
        """调用LLM对话

        :param messages: OpenAI-format message list ``[{"role": ..., "content": ...}, ...]``
        :param provider: Provider key；为空时取管理端设置的当前 provider
        :param temperature: Sampling temperature (0-2)
        :param tools: Optional list of tool definitions for function calling
        :param model: 期望模型名（如 Agent.model）；不匹配 provider 时自动回退默认
        :param source: 调用来源标签（用于 Token 统计），默认取 request_context
        """
        provider = self._active_provider(provider)
        config = self.providers.get(provider)
        if not config:
            return f"暂不支持该模型: {provider}"
        use_model = self._resolve_model(provider, model)
        call_source = source

        if not config["api_key"] or config["api_key"] in ("your-key-here", "sk-your-key", "", "none"):
            # 演示模式：根据用户消息和角色返回相关回复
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
                "提示：配置API Key后可获得更精准的回答"
            )

        request_body = {
            "model": use_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            request_body["tools"] = tools
            request_body["tool_choice"] = "auto"

        # 含限流重试：Kimi/Moonshot 并发与 RPM 限制较严，遇限流退避重试
        last_err = ""
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.post(
                        f"{config['base_url']}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {config['api_key']}",
                            "Content-Type": "application/json",
                        },
                        json=request_body,
                    )
                    data = resp.json()
            except httpx.TimeoutException:
                last_err = "请求超时"
                await asyncio.sleep(1.2 * (attempt + 1))
                continue
            except Exception as e:  # noqa: BLE001
                return f"AI服务调用失败: {str(e)}"

            if "choices" in data and data["choices"]:
                choice = data["choices"][0]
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

        return f"AI服务({provider}/{use_model})返回异常: {last_err}"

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
        """处理函数调用：执行工具 → 返回结果 → 获取LLM最终回复"""
        from ..skills.registry import registry as skill_registry

        # 把LLM的回复追加到消息列表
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

            # 执行技能
            result = await skill_registry.execute(fn_name, **fn_args)

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "name": fn_name,
                "content": json.dumps(result, ensure_ascii=False),
            })

        # 第二次调用LLM：传入工具执行结果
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
        """Text-to-SQL - 将自然语言转为SQL查询

        :param question: 用户自然语言问题
        :param schema_info: 数据库表结构描述
        :returns: SQL查询语句
        """
        prompt = (
            "你是一个SQL专家。根据以下数据库表结构，将用户的问题转换为SQL查询语句。\n\n"
            f"数据库表结构：\n{schema_info}\n\n"
            "规则：\n"
            "1. 只生成SELECT查询\n"
            "2. 必须添加LIMIT 50限制\n"
            "3. 使用中文别名\n\n"
            f"用户问题：{question}\n\n"
            "只返回SQL语句，不要解释。"
        )

        return await self.chat(
            messages=[{"role": "user", "content": prompt}],
            provider=None,
            temperature=0.1,
            source="query",
        )


# Global singleton
llm_service = LLMService()
