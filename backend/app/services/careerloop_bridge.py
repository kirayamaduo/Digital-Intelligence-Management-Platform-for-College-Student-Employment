"""Server-to-server client for the CareerLoop integration boundary."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from ..core.config import settings


class CareerLoopBridgeError(Exception):
    """Base exception safe to translate at the API boundary."""


class CareerLoopBridgeUnavailable(CareerLoopBridgeError):
    """The Spring service cannot currently be reached or trusted."""


class CareerLoopBridgeRejected(CareerLoopBridgeError):
    """The Spring service rejected a valid bridge request."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def unwrap_spring_result(payload: Any) -> Any:
    """Unwrap the shared Spring ``Result<T>`` envelope.

    Integration endpoints intentionally require the envelope so that a proxy
    returning an HTML page or an unrelated JSON object is never treated as a
    successful identity assertion.
    """
    if not isinstance(payload, dict) or "code" not in payload or "data" not in payload:
        raise CareerLoopBridgeUnavailable("CareerLoop 返回了无法识别的数据")
    try:
        code = int(payload.get("code"))
    except (TypeError, ValueError) as exc:
        raise CareerLoopBridgeUnavailable("CareerLoop 返回了无法识别的数据") from exc
    if code != 200:
        # The Spring exception handler deliberately returns the Result envelope
        # with HTTP 200 for business exceptions, including code=5xx. Preserve
        # that service-failure meaning so callers do not blame or rate-limit a
        # student for Redis/database outages.
        if code >= 500:
            raise CareerLoopBridgeUnavailable("CareerLoop 暂时不可用，请稍后重试")
        message = str(payload.get("message") or "CareerLoop 拒绝了本次请求")
        if 400 <= code < 500:
            raise CareerLoopBridgeRejected(message, code)
        raise CareerLoopBridgeUnavailable("CareerLoop 返回了无法识别的数据")
    return payload.get("data")


class CareerLoopBridgeClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        bridge_key: str | None = None,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (base_url or settings.CAREERLOOP_BRIDGE_BASE_URL).rstrip("/")
        self.bridge_key = bridge_key if bridge_key is not None else settings.CAREERLOOP_BRIDGE_KEY
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.CAREERLOOP_BRIDGE_TIMEOUT_SECONDS
        )
        self.transport = transport

    async def _request(self, method: str, path: str, *, json: dict | None = None) -> Any:
        if not self.bridge_key:
            raise CareerLoopBridgeUnavailable("CareerLoop 跨端服务尚未配置")
        headers = {
            "X-Career-Bridge-Key": self.bridge_key,
            "Accept": "application/json",
        }
        timeout = httpx.Timeout(self.timeout_seconds)
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=timeout,
                transport=self.transport,
            ) as client:
                response = await client.request(method, path, json=json)
        except httpx.RequestError as exc:
            raise CareerLoopBridgeUnavailable("CareerLoop 暂时不可用，请稍后重试") from exc

        if response.status_code >= 500:
            raise CareerLoopBridgeUnavailable("CareerLoop 暂时不可用，请稍后重试")
        try:
            payload = response.json()
        except ValueError as exc:
            raise CareerLoopBridgeUnavailable("CareerLoop 返回了无法识别的数据") from exc
        try:
            return unwrap_spring_result(payload)
        except CareerLoopBridgeRejected as exc:
            if 400 <= response.status_code < 500:
                exc.status_code = response.status_code
            raise

    async def consume_link_code(self, code: str) -> dict:
        data = await self._request("POST", "/link-code/consume", json={"code": code})
        if not isinstance(data, dict):
            raise CareerLoopBridgeUnavailable("CareerLoop 未返回账号信息")
        return data

    async def get_passport(self, external_user_id: str) -> dict:
        safe_id = quote(str(external_user_id), safe="")
        data = await self._request("GET", f"/students/{safe_id}/passport")
        if not isinstance(data, dict):
            raise CareerLoopBridgeUnavailable("CareerLoop 未返回成长护照")
        return data

    async def create_intervention(self, external_user_id: str, payload: dict) -> Any:
        safe_id = quote(str(external_user_id), safe="")
        return await self._request(
            "POST",
            f"/students/{safe_id}/interventions",
            json=payload,
        )


careerloop_bridge = CareerLoopBridgeClient()
