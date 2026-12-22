# -*- coding: utf-8 -*-
"""回复生成：优先用大模型(带多轮记忆+长期画像+角色人设+会话轨迹策略)，
否则按角色风格降级到本地模板（带去重，避免连续重复同一句安慰）。

底层调用统一走 services/llm_client（共享连接池、断路器、日志、指标）。
"""
from contextlib import aclosing
import re

from .. import personas
from . import llm_client, role_card


def _fallback(persona_id: str, emotion: dict, recent_replies: list[str],
              policy: dict | None, user_message: str = "",
              memory_events: list[dict] | None = None) -> str:
    if policy:
        choice = role_card.fallback(policy.get("card"), recent_replies,
                                    lambda line: _policy_violation(line, policy))
        if choice:
            return choice
        return personas.policy_fallback_reply(
            persona_id, emotion, policy, recent_replies=recent_replies,
            user_message=user_message, memory_events=memory_events)
    return personas.fallback_reply(persona_id, emotion, recent_replies=recent_replies)


def _policy_violation(text: str, policy: dict | None) -> str:
    """生成后底线校验；区分否定提及、修辞问句和真正对用户的追问。"""
    if not policy:
        return ""
    if not policy.get("allow_question", True):
        for segment in re.findall(r"[^？?]*[？?]", text):
            rhetorical = bool(re.search(r"为什么|凭什么|谁说|哪有|难道", segment))
            addressed = bool(re.search(r"你|您|大家觉得|各位", segment))
            if not (rhetorical and not addressed):
                return "question_not_allowed"
        if re.search(r"告诉我|跟我说说|说说你|你讲讲|你先说|展开说说|具体说说", text):
            return "question_not_allowed"
    if not policy.get("allow_advice", True):
        advice_markers = (
            "建议", "办法", "步骤", "试试", "练习", "深呼吸", "要不要", "不妨",
            "不如", "应该", "先做", "先吃", "先休息", "一步一步", "可以写", "可以说",
            "先去", "去喝", "去走", "散步", "喝杯水", "出去走", "要不", "你可以",
            "试着", "休息一下", "睡一觉", "吃点", "松开", "放松", "吸气", "呼气",
        )
        for marker in advice_markers:
            for match in re.finditer(re.escape(marker), text):
                prefix = text[max(0, match.start() - 8):match.start()]
                if re.search(r"(?:不|别|无需|无须|不用|不要|先不|不再|没有)[^，。！？；]{0,6}$", prefix):
                    continue
                return "advice_not_allowed"
    return ""


def _build_messages(emotion: dict, user_message: str, history: list[dict],
                    profile_text: str, intent: str, persona_id: str,
                    strategy_text: str = "", length_text: str = "",
                    knowledge_text: str = "", persona_memory_text: str = "",
                    demonstration_text: str = "") -> list[dict]:
    msgs = [{"role": "system", "content": personas.system_prompt(persona_id)}]
    if profile_text:
        msgs.append({"role": "system", "content": "【用户长期画像】" + profile_text})
    if persona_memory_text:
        msgs.append({"role": "system", "content": persona_memory_text})
    if demonstration_text:
        msgs.append({"role": "system", "content": demonstration_text})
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
                     knowledge_text: str = "",
                     policy: dict | None = None,
                     persona_memory_text: str = "",
                     demonstration_text: str = "",
                     persona_memory_events: list[dict] | None = None) -> tuple[str, str, dict]:
    """返回 (回复文本, 来源, 用量信息)。source 为 llm / template / template_degraded。

    用量信息：{"model": 实际模型, "usage": {prompt/completion/total_tokens}}，
    非 LLM 来源时为空 dict。include_messages=True 时附 "messages"（发给 LLM 的
    完整消息数组，仅供链路追踪展示；llm_usage.record 只读 token 字段，不会落库）。
    """
    if (policy or {}).get("card", {}).get("move") == "quiet":
        return _fallback(persona_id, emotion, recent_replies or [], policy,
                         user_message, persona_memory_events), "template", {}
    if llm_client.configured():
        used_model = model or llm_client.settings.LLM_MODEL
        messages = _build_messages(emotion, user_message, history, profile_text,
                                   intent, persona_id, strategy_text, length_text,
                                   knowledge_text, persona_memory_text, demonstration_text)
        reply, usage = await llm_client.chat(messages, scene="reply",
                                             model=used_model, temperature=0.75)
        if reply:
            reply = role_card.edit_repetition(reply, (policy or {}).get("card"), recent_replies)
            violation = not reply or _policy_violation(reply, policy)
            extra = {"messages": messages} if include_messages else {}
            if violation:
                return (_fallback(persona_id, emotion, recent_replies or [], policy,
                                  user_message, persona_memory_events),
                        "template_degraded",
                        {"model": used_model, "usage": usage or {}, **extra})
            return reply, "llm", {"model": used_model, "usage": usage or {}, **extra}
        # LLM 调用失败（断路器/日志/指标已在 llm_client 内处理）→ 降级模板
        extra = {"messages": messages} if include_messages else {}
        return (_fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events),
                "template_degraded", {"model": used_model, "usage": usage or {}, **extra})

    return (_fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events),
            "template", {})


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
                            knowledge_text: str = "",
                            policy: dict | None = None,
                             persona_memory_text: str = "",
                             demonstration_text: str = "",
                             persona_memory_events: list[dict] | None = None):
    """流式生成回复。yield 事件 dict：
    {"type": "chunk", "content": "..."}   逐段文本
    {"type": "done", "content": "...", "source": "...", "model": "...", "usage": {...}}  完整回复+来源+用量

    断路器 OPEN 或 LLM 未配置时直接 yield 模板回复（一次性）。
    """
    if (policy or {}).get("card", {}).get("move") == "quiet" or not llm_client.configured():
        reply = _fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events)
        yield {"type": "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template"}
        return

    used_model = model or llm_client.settings.LLM_MODEL
    messages = _build_messages(emotion, user_message, history, profile_text,
                               intent, persona_id, strategy_text, length_text,
                               knowledge_text, persona_memory_text, demonstration_text)

    full_content = ""
    usage: dict = {}
    buffered = bool(policy and (not policy.get("allow_question", True)
                               or not policy.get("allow_advice", True)))
    try:
        events = llm_client.chat_stream(messages, scene="reply_stream",
                                        model=used_model, temperature=0.75)
        async with aclosing(events):
            async for event in events:
                if event["type"] == "delta":
                    full_content += event["text"]
                    if not buffered:
                        yield {"type": "chunk", "content": event["text"]}
                else:
                    full_content = event["content"]
                    usage = event.get("usage") or {}
    except llm_client.LLMError:
        # 流式调用失败：降级到符合本轮行为的角色模板，但保留已发生的模型用量。
        reply = _fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events)
        emitted = bool(full_content) and not buffered
        extra = {"messages": messages} if include_messages else {}
        yield {"type": "replace" if emitted else "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template_degraded",
               "model": used_model, "usage": usage, **extra}
        return

    if buffered:
        full_content = role_card.edit_repetition(
            full_content, (policy or {}).get("card"), recent_replies)
    violation = not full_content or _policy_violation(full_content, policy)
    if violation:
        reply = _fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events)
        extra = {"messages": messages} if include_messages else {}
        yield {"type": "replace" if full_content and not buffered else "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template_degraded",
               "model": used_model, "usage": usage, **extra}
        return
    if buffered and full_content:
        yield {"type": "chunk", "content": full_content}
    extra = {"messages": messages} if include_messages else {}
    yield {"type": "done", "content": full_content, "source": "llm",
           "model": used_model, "usage": usage, **extra}
