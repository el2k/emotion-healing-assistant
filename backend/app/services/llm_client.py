# -*- coding: utf-8 -*-
"""统一的 LLM 调用客户端：全项目所有大模型调用（情绪分析 / 回复生成 / 流式回复 /
情绪洞察 / 记忆维基编译）都经由这里，保证行为一致：

- 共享 httpx.AsyncClient（复用连接池，不再每次调用都新建 TCP/TLS 连接）；
- 统一超时（LLM_TIMEOUT）；统一鉴权头（LLM_BASE_URL 变化只需改 .env）；
- 断路器覆盖所有调用：连续失败自动 OPEN，全部调用方直接降级，不再每条消息都去撞超时；
- 失败必留日志（状态码 + 响应片段），不再被 `except Exception: return None` 静默吞掉；
- 每次调用记录到请求指标（按 scene 区分场景）。

调用方约定：
  content, usage = await llm_client.chat(...)        # None, {} = 失败，请走降级路径
  async for event in llm_client.chat_stream(...):    # delta 事件；HTTP 失败抛 LLMError
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import AsyncIterator
from urllib.parse import urlparse

import httpx

from ..config import settings
from ..observability import llm_breaker, metrics

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


class LLMError(RuntimeError):
    """LLM 调用失败（HTTP 错误 / 响应解析失败）。"""


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            base_url=settings.LLM_BASE_URL,
            headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"} if settings.LLM_API_KEY else {},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _client


async def aclose() -> None:
    """应用关闭时释放底层连接。"""
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def configured() -> bool:
    return bool(settings.LLM_ENABLED and settings.LLM_API_KEY)


def _acquire_request():
    if not configured():
        return None
    permit = llm_breaker.acquire()
    if permit is None:
        llm_breaker.record_reject()
    return permit


def _payload(model: str | None, messages: list[dict], temperature: float,
             stream: bool) -> dict:
    p = {"model": model or settings.LLM_MODEL, "messages": messages,
         "temperature": temperature}
    # 百炼的同一兼容端点按模型校验参数。其他供应商保留原有协议。
    if urlparse(settings.LLM_BASE_URL).hostname == "dashscope.aliyuncs.com":
        if p["model"] in {"qwen4-max", "qwen4-35b-a3b", "deepseek-v4.1-flash-1214"}:
            p["enable_thinking"] = False
        elif p["model"] in {"kimi-k3.1-pro", "glm-5.4"}:
            p.pop("temperature")
    if stream:
        p["stream"] = True
        p["stream_options"] = {"include_usage": True}  # 末尾 chunk 返回 token 用量
    return p


def _log_failure(scene: str, exc: Exception, status: int | None = None,
                 body: str = "") -> None:
    detail = f"HTTP {status} body={body[:200]!r}" if status is not None else f"{type(exc).__name__}: {exc}"
    logger.warning("LLM 调用失败（scene=%s）：%s", scene, detail)


async def chat(messages: list[dict], *, scene: str, model: str | None = None,
               temperature: float = 0.75) -> tuple[str | None, dict]:
    """非流式调用。返回 (回复文本, usage)；不可用/失败返回 (None, {})。"""
    permit = _acquire_request()
    if permit is None:
        return None, {}

    start = time.time()
    try:
        resp = await _get_client().post(
            "/chat/completions",
            json=_payload(model, messages, temperature, stream=False),
            timeout=settings.LLM_TIMEOUT,
        )
        latency = time.time() - start
        resp.raise_for_status()
        body = resp.json()
        content = (body.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        usage = body.get("usage") or {}
        if not content.strip():
            llm_breaker.record_failure("LLM returned empty")
            metrics.record_llm(scene, latency * 1000, success=False, fallback=True)
            _log_failure(scene, LLMError("回复为空"))
            return None, {}
        llm_breaker.record_success()
        metrics.record_llm(scene, latency * 1000, success=True)
        return content.strip(), usage
    except asyncio.CancelledError:
        llm_breaker.abandon(permit)
        raise
    except httpx.HTTPStatusError as exc:
        latency = time.time() - start
        llm_breaker.record_failure(f"HTTP {exc.response.status_code}")
        metrics.record_llm(scene, latency * 1000, success=False, fallback=True)
        _log_failure(scene, exc, status=exc.response.status_code,
                     body=exc.response.text)
        return None, {}
    except Exception as exc:  # noqa: BLE001  网络错误/超时/JSON 解析失败
        latency = time.time() - start
        llm_breaker.record_failure(str(exc)[:100])
        metrics.record_llm(scene, latency * 1000, success=False, fallback=True)
        _log_failure(scene, exc)
        return None, {}


async def chat_stream(messages: list[dict], *, scene: str, model: str | None = None,
                      temperature: float = 0.75) -> AsyncIterator[dict]:
    """流式调用。yield 事件：
      {"type": "delta", "text": "..."}
      {"type": "done", "content": 完整文本, "usage": {...}}
    HTTP 失败抛 LLMError（调用方捕获后走降级路径）；可用性检查在本函数开始处完成，
    未配置或断路器拒绝调用时抛 LLMError。
    """
    permit = _acquire_request()
    if permit is None:
        raise LLMError("LLM 不可用（未配置或断路器打开）")

    start = time.time()
    full = ""
    usage: dict = {}
    completed = False
    try:
        async with _get_client().stream(
                "POST", "/chat/completions",
                json=_payload(model, messages, temperature, stream=True),
                timeout=settings.LLM_TIMEOUT) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str.strip() == "[DONE]":
                    completed = True
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if chunk.get("usage"):
                    usage = chunk["usage"]
                choice = (chunk.get("choices") or [{}])[0]
                completed = completed or bool(choice.get("finish_reason"))
                delta = choice.get("delta") or {}
                text = delta.get("content") or ""
                if text:
                    full += text
                    yield {"type": "delta", "text": text}
    except (asyncio.CancelledError, GeneratorExit):
        llm_breaker.abandon(permit)
        raise
    except httpx.HTTPStatusError as exc:
        llm_breaker.record_failure(str(exc)[:100])
        metrics.record_llm(scene, (time.time() - start) * 1000, success=False, fallback=True)
        _log_failure(scene, exc, status=exc.response.status_code)
        raise LLMError(f"LLM HTTP {exc.response.status_code}") from exc
    except Exception as exc:  # noqa: BLE001
        llm_breaker.record_failure(str(exc)[:100])
        metrics.record_llm(scene, (time.time() - start) * 1000, success=False, fallback=True)
        _log_failure(scene, exc)
        raise LLMError(f"LLM 流式调用失败：{type(exc).__name__}") from exc

    latency = time.time() - start
    if not completed or not full.strip():
        reason = "LLM 流式响应未完成" if not completed else "LLM 流式返回为空"
        llm_breaker.record_failure(reason)
        metrics.record_llm(scene, latency * 1000, success=False, fallback=True)
        raise LLMError(reason)
    llm_breaker.record_success()
    metrics.record_llm(scene, latency * 1000, success=True)
    yield {"type": "done", "content": full.strip(), "usage": usage}
