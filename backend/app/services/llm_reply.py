# -*- coding: utf-8 -*-
"""回复生成：优先用大模型(带多轮记忆+长期画像+角色人设+会话轨迹策略)，
否则按角色风格降级到本地模板（带去重，避免连续重复同一句安慰）。

底层调用统一走 services/llm_client（共享连接池、断路器、日志、指标）。
"""
import logging
import time

from .. import personas
from . import llm_client

logger = logging.getLogger(__name__)


def _build_messages(emotion: dict, user_message: str, history: list[dict],
                    profile_text: str, intent: str, persona_id: str,
                    strategy_text: str = "", length_text: str = "",
                    knowledge_text: str = "") -> list[dict]:
    msgs = [{"role": "system", "content": personas.system_prompt(persona_id)}]
    if profile_text:
        msgs.append({"role": "system", "content": "【用户长期画像】" + profile_text})
    if knowledge_text:
        msgs.append({"role": "system", "content": knowledge_text})
    for h in history or []:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            msgs.append({"role": h["role"], "content": h["content"]})
    high_risk = bool(emotion.get("high_risk"))
    meta = (f"【当前情绪】{emotion['emotion_type']}；【意图】{intent or '倾诉'}；"
            f"【危机风险】{'是' if high_risk else '否'}")
    msgs.append({"role": "system", "content": meta})
    if strategy_text:
        msgs.append({"role": "system", "content": strategy_text})
    if length_text:
        msgs.append({"role": "system", "content": "【长度要求】" + length_text})
    msgs.append({"role": "user", "content": user_message})
    return msgs


async def generate(emotion: dict, user_message: str = "",
                   history: list[dict] | None = None,
                   profile_text: str = "",
                   intent: str = "",
                   persona_id: str = "nuan",
                   recent_replies: list[str] | None = None,
                   strategy_text: str = "",
                   length_text: str = "",
                   model: str | None = None,
                   include_messages: bool = False,
                   knowledge_text: str = "") -> tuple[str, str, dict]:
    """返回 (回复文本, 来源, 用量信息)。source 为 llm / template / template_degraded。

    用量信息：{"model": 实际模型, "usage": {prompt/completion/total_tokens}}，
    非 LLM 来源时为空 dict。include_messages=True 时附 "messages"（发给 LLM 的
    完整消息数组，仅供链路追踪展示；llm_usage.record 只读 token 字段，不会落库）。
    """
    if llm_client.available():
        used_model = model or llm_client.settings.LLM_MODEL
        messages = _build_messages(emotion, user_message, history, profile_text,
                                   intent, persona_id, strategy_text, length_text,
                                   knowledge_text)
        reply, usage = await llm_client.chat(messages, scene="reply",
                                             model=used_model, temperature=0.75)
        if reply:
            extra = {"messages": messages} if include_messages else {}
            return reply, "llm", {"model": used_model, "usage": usage or {}, **extra}
        # LLM 调用失败（断路器/日志/指标已在 llm_client 内处理）→ 降级模板
        return (personas.fallback_reply(persona_id, emotion,
                                        recent_replies=recent_replies or []),
                "template_degraded", {})

    if llm_client.configured():
        llm_breaker_reject()
    return (personas.fallback_reply(persona_id, emotion,
                                    recent_replies=recent_replies or []),
            "template", {})


def llm_breaker_reject() -> None:
    from ..observability import llm_breaker
    llm_breaker.record_reject()


async def generate_stream(emotion: dict, user_message: str = "",
                          history: list[dict] | None = None,
                          profile_text: str = "",
                          intent: str = "",
                          persona_id: str = "nuan",
                          recent_replies: list[str] | None = None,
                          strategy_text: str = "",
                          length_text: str = "",
                          model: str | None = None,
                          include_messages: bool = False,
                          knowledge_text: str = ""):
    """流式生成回复。yield 事件 dict：
    {"type": "chunk", "content": "..."}   逐段文本
    {"type": "done", "content": "...", "source": "...", "model": "...", "usage": {...}}  完整回复+来源+用量

    断路器 OPEN 或 LLM 未配置时直接 yield 模板回复（一次性）。
    """
    if not llm_client.available():
        if llm_client.configured():
            llm_breaker_reject()
        reply = personas.fallback_reply(persona_id, emotion,
                                        recent_replies=recent_replies or [])
        yield {"type": "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template"}
        return

    used_model = model or llm_client.settings.LLM_MODEL
    messages = _build_messages(emotion, user_message, history, profile_text,
                               intent, persona_id, strategy_text, length_text,
                               knowledge_text)

    full_content = ""
    usage: dict = {}
    try:
        async for event in llm_client.chat_stream(messages, scene="reply_stream",
                                                  model=used_model, temperature=0.75):
            if event["type"] == "delta":
                full_content += event["text"]
                yield {"type": "chunk", "content": event["text"]}
            else:
                usage = event.get("usage") or {}
    except llm_client.LLMError:
        # 流式调用失败：降级到角色模板（断路器/日志/指标已在 llm_client 内处理）
        reply = personas.fallback_reply(persona_id, emotion,
                                        recent_replies=recent_replies or [])
        yield {"type": "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template_degraded"}
        return

    extra = {"messages": messages} if include_messages else {}
    yield {"type": "done", "content": full_content, "source": "llm",
           "model": used_model, "usage": usage, **extra}
