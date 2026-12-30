# -*- coding: utf-8 -*-
"""回复生成：优先用大模型(带多轮记忆+长期画像+角色人设+会话轨迹策略)，
否则按角色风格降级到本地模板（带去重，避免连续重复同一句安慰）。

底层调用统一走 services/llm_client（共享连接池、断路器、日志、指标）。
"""
from contextlib import aclosing
from time import perf_counter
import re

from .. import personas
from ..config import settings
from . import llm_client, reply_grounding, response_focus, role_card


_WEIGHING_REPLIES = {
    "nuan": "想归想，那点顾虑也一直在。",
    "yui": "啊，刚有点心动，又有点打退堂鼓了。",
    "mama": "是挺想的，心里又有点不踏实。",
    "sister": "想是真的，犹豫也是真的。两码事。",
    "hinata": "嗯……心里还有点犹豫。",
    "zhongli": "心有所向，也有顾虑。两者并不相悖。",
}

_SHARE_REPLIES = {
    "nuan": "嗯，这个细节我听到了。",
    "yui": "哦，原来是这样啊。",
    "mama": "嗯，听你这么一说就明白了。",
    "sister": "行，我听明白了。",
    "hinata": "嗯……原来是这样。",
    "zhongli": "原来如此。",
}


def _fallback(persona_id: str, emotion: dict, recent_replies: list[str],
              policy: dict | None, user_message: str = "",
              memory_events: list[dict] | None = None) -> str:
    if policy:
        card = policy.get("card") or {}
        if card.get("recipient_draft"):
            return "这次没能生成可靠的正文。请稍后重试。"
        if "self_correction" in card.get("fact_limits", ()):
            return "好，按你刚说的来。"
        if card.get("delivery") == "weighing":
            line = _WEIGHING_REPLIES.get(persona_id, "嗯，心里还有点犹豫。")
            return "还在两头掂量呢。" if line in recent_replies[-1:] else line
        if (card.get("stage_reason") in ("distance_set", "distrust_set")
                and policy.get("behavior") in ("listen", "chat")):
            return "好的，我会注意分寸。"
        choice = role_card.fallback(policy.get("card"), recent_replies,
                                    lambda line: _policy_violation(line, policy))
        if choice:
            return choice
        # Ordinary sharing has no greeting bank. Emotion polarity alone cannot
        # establish an achievement. Keep direct questions and recall separate.
        if (policy.get("behavior") == "chat" and card.get("delivery") in
                ("observation", "voice", "standard") and card.get("move") == "answer"
                and policy.get("reason") != "memory_context"):
            line = _SHARE_REPLIES.get(persona_id, "嗯，原来是这样。")
            return "嗯，我听到了。" if line in recent_replies[-1:] else line
        reply = personas.policy_fallback_reply(
            persona_id, emotion, policy, recent_replies=recent_replies,
            user_message=user_message, memory_events=memory_events)
        if card.get("stage") == "user_distance" and _policy_violation(reply, policy) == "distance":
            return "好的，我听到了。"
        return reply
    return personas.fallback_reply(persona_id, emotion, recent_replies=recent_replies)


_RECIPIENT_QUESTION = re.compile(
    r"(?:^|[。！\n，,])\s*(?:请问|烦请|能否请|您|贵方|贵司|贵店|贵校|贵院|"
    r"(?:我)?想(?:再)?(?:确认|咨询|请问|问一下)(?=[^。！？?\n]{0,36}(?:能否|可否|能不能|可不可以|是否|吗)))"
    r"[^。！？?\n]{0,60}[？?]$")
_EDITOR_QUESTION = re.compile(
    r"你(?!好|们)|用户|这样写|这样发|还需要|要我|修改|满意|改一改|补充一下|语气|这个版本|这样(?:行|可以)吗")


def _outgoing_question(segment, card, first):
    if not card.get("recipient_draft") or _EDITOR_QUESTION.search(segment.split("。")[-1]):
        return False
    if _RECIPIENT_QUESTION.search(segment):
        return True
    # Bare questions require an explicit request to ask the recipient. Keep
    # this exception local to logistical questions, not follow-ups to the user.
    return bool(first and card.get("ask_recipient") and re.search(
        r"(?:营业|开门|有空位|能否|能不能|可否|可不可以|是否|几点|有名额|方便吗|由谁|谁来|谁承担)[^。！？?\n]{0,32}[？?]$",
        segment) and not re.search(r"我帮|帮你|我来|换个|改成|写成|加上|这(?:句|样|段)|您觉得|文案", segment))


def _policy_violation(text: str, policy: dict | None) -> str:
    """生成后底线校验；区分否定提及、修辞问句和真正对用户的追问。"""
    if not policy:
        return ""
    if (policy.get("card", {}).get("stage") == "user_distance"
            and re.search(r"(?:^|[，。！!\s])(?:宝贝|乖乖|亲爱的|小可爱|孩子|丫头|乖女儿|乖儿子|小笨蛋)|(?:妈|姐|哥哥|姐姐|妈妈)(?:在呢|抱抱|心疼|替你|给你|陪你)", text)):
        return "distance"
    if not policy.get("allow_question", True):
        for index, segment in enumerate(re.findall(r"[^？?]*[？?]", text)):
            # Only a question in a requested outgoing message can address
            # its recipient. Check every question, including trailing ones.
            if _outgoing_question(segment, policy.get("card", {}), index == 0):
                continue
            rhetorical = bool(re.search(r"为什么|凭什么|谁说|哪有|难道", segment))
            addressed = bool(re.search(r"你|您|大家觉得|各位", segment))
            if not (rhetorical and not addressed):
                return "question_not_allowed"
        if re.search(r"告诉我|跟我说说|说说你|你讲讲|你先说|展开说说|具体说说", text):
            return "question_not_allowed"
    if not policy.get("allow_advice", True):
        if policy.get("card", {}).get("delivery") in ("weighing", "voice", "observation", "standard") and re.search(
                r"(?:^|[，。！？,!?；;—\n])\s*(?:你|那就)?(?:先别急着|先别(?:买|报|去|做|选|定)|"
                r"先(?:借|租|报|买|找)|别急着(?:买|报|去|做|选|定))"
                r"|(?:^|[，。！？,!?；;—\n])[^，。！？,!?；;—\n否不没说问]{0,8}(?:可以|不妨)先(?:借|租|报|买|找|问|做|去)", text):
            return "advice_not_allowed"
        # Check each cue in isolation. A descriptive first clause cannot excuse
        # a separate instruction later in the same sentence.
        if re.search(r"为什么不试试|难道你不应该|没法不建议你"
                     r"|(?:^|[，。！？,!?；;\n])(?:所以|那就|不然)?(?:你)?(?:今晚|明天|现在)?(?:"
                     r"最好(?:先|去|请|找|把|问|回|别)|得把|记得按时(?:吃|睡|休息)|"
                     r"(?:去散个步吧|早点(?:睡|休息)|先?列个清单|喝点热水|写日记吧|请个假吧)(?=[吧啊呀哦啦。！？，、,!?；;\s]|$))", text):
            return "advice_not_allowed"
        advice_markers = (
            "建议", "办法", "步骤", "试试", "练习", "深呼吸", "要不要", "不妨",
            "不如", "应该", "先做", "先吃", "先休息", "一步一步", "可以写", "可以说",
            "先去", "去喝", "去走", "散步", "喝杯水", "出去走", "要不", "你可以",
            "试着", "休息一下", "睡一觉", "吃点", "松开", "放松", "吸气", "呼气",
        )
        for marker in advice_markers:
            for match in re.finditer(re.escape(marker), text):
                prefix = text[max(0, match.start() - 8):match.start()]
                suffix = text[match.end():match.end() + 10]
                if marker == "要不" and suffix.startswith("是"):
                    continue
                if marker == "试试" and re.search(r"(?:还想|想|打算|准备)去?$", prefix) and re.match(
                        r"(?:的(?:心情|念头|想法|兴致)|看?又怕|看?[，,]又怕)", suffix):
                    continue
                if marker in ("要不", "要不要") and re.search(r"(?:纠结|犹豫|在想|考虑|权衡)(?:着|的是|过)?$", prefix):
                    continue
                if marker == "应该" and re.match(
                        r"(?:很|挺|有点|蛮|特别)(?:累|难过|伤心|委屈|舍不得|开心|紧张|高兴|不容易)"
                        r"|(?:到家|结束)了|的[。！!，,]", suffix):
                    continue
                if marker in ("练习", "散步", "深呼吸", "建议", "办法"):
                    if marker == "散步" and re.match(r"(?:听着|听起来|看起来|的地方|的感觉|这件事)", suffix):
                        continue
                    if (marker in ("建议", "办法") and re.search(
                            r"(?:说的|提的|给的|那个|那条|试过很多|你的|他的|她的|这是个好|这算什么)$", prefix)):
                        continue
                    if marker == "练习" and prefix.endswith("说的"):
                        continue
                    if marker in ("练习", "散步") and re.match(r"了|的时候|回来的|路线|确实|对身体|册", suffix):
                        continue
                if marker == "你可以" and re.match(r"的[。！!，,]", suffix):
                    continue
                if re.search(r"(?:不|别|无需|无须|不用|不要|先不|不再|没有)[^，。！？；]{0,6}$", prefix):
                    continue
                return "advice_not_allowed"
    return ""


# Scope checks to common, high-confidence errors. A model's own earlier wording
# (including demonstrations) is never evidence of what the user said.
_DRAFT_CHECKS = (
    (r"是我(?:的)?(?:疏漏|疏忽|失误|责任|错|没做)|我(?:有责任|没做到位|承担责任)|向您道歉",
     r"认错|道歉|致歉|我的责任|我有责任|我(?:的)?(?:失误|疏忽|疏漏|错了)|承担责任"),
    (r"我(?:一定|会(?!前|上|后|议)|保证|承诺)|我将(?:会|在|把|尽快)|(?:后续|接下来|稍后|回头|之后).{0,5}我(?:再|会|来|把|跟进|整理|补|发|做|改)|我(?:整理|提交|发给|补发|尽快)",
     r"承诺|我会(?!前|上|后|议)|我将|我保证|保证书|表态|我(?:来|整理|提交|发给|补发|尽快)|后续我"),
    (r"(?:工作|交接|进度|任务).{0,6}已(?:经)?(?:提前)?(?:做好|安排|完成|交接)|不(?:会)?影响(?:工作|进度|整体安排)",
     r"已(?:经)?(?:提前)?(?:做好|安排|完成|交接)|不(?:会)?影响"),
    (r"(?:单据|单子|凭证|记录).{0,12}(?:费用|金额|明细)", r"费用明细|金额|单据.{0,8}费用"),
    (r"附件|附上|随附|附当时|[Xx某]+月|[Xx某]+日", r"附件|附上|随附|占位符"),
    (r"处理方案|应对方案|整改方案|补救措施|预防措施|应对思路", r"方案|措施|应对|解决办法"),
)


_WEEKDAY = re.compile(r"(?:周|星期|礼拜)([一二三四五六日天])")
_EXCLUDED_DAY = re.compile(r"(?:不是|并非|不要|不在|不选|不去|排除|取消|别选)\s*$")


def _conflicting_day(draft, messages):
    """Compare a single explicit target weekday. Skip multi-date schedules."""
    def days(text):
        return {m[1].replace("天", "日") for m in _WEEKDAY.finditer(text)
                if not _EXCLUDED_DAY.search(text[:m.start()])}

    written = days(draft)
    if not written:
        return False
    for index, text in enumerate(reversed(messages)):
        if index and re.search(r"换个话题|另外一件事|另一个话题", text):
            break
        if _WEEKDAY.search(text):
            if index and not re.search(r"改|更正|记错|说错|弄错|记岔|不是|定在|确定|才对", text):
                break
            target = days(text)
            return len(target) == 1 and bool(written - target)
        if re.search(r"换个话题|另外一件事|另一个话题|不提日期|不写时间", text):
            break
    return False


def _needs_revision(text, policy, history, user_message):
    card = (policy or {}).get("card", {})
    if not text or card.get("engine") != 3:
        return ""
    fact_error = response_focus.fact_revision(text, card, user_message, history)
    if fact_error:
        return fact_error
    if (settings.REPLY_GROUNDING_ENABLED
            and card.get("delivery") in ("standard", "observation", "voice")
            and card.get("id") in response_focus.active_roles()
            and policy.get("behavior") in ("chat", "celebrate", "listen")
            and card.get("move") not in ("quiet", "space", "chat")
            and not card.get("masked") and not card.get("focus_shift")
            and not card.get("one_sentence") and not card.get("recipient_draft")
            and card.get("subject") not in ("quoted", "fictional")):
        reason = reply_grounding.check(text, user_message)
        if reason:
            return reason
    user_turns = [m["content"] for m in (history or []) if m.get("role") == "user"][-3:] + [user_message]
    evidence = "\n".join(user_turns)
    if card.get("recipient_draft"):
        if _conflicting_day(text, user_turns):
            return "核对用户最近一次明确指定的星期，保留未改的数量和条件，舍弃旧日期。只写正文。"
        # Calendar qualifiers are easily fabricated even with the right date.
        periods = re.findall(r"凌晨|早上|上午|中午|下午|傍晚|晚上|夜里|(?<=[一二三四五六天日号])晚(?!会|点|餐)", text)
        if any(period not in evidence for period in periods):
            return "省去用户未给的时段，只写明确指定的日期或时间。只输出消息正文。"
        if _policy_violation(text, policy) == "question_not_allowed":
            return "不要向用户追问。将需要收件人确认的事项改成请求句，只输出可发送的正文。"
    if card.get("one_sentence") or card.get("recipient_draft"):
        if any(re.search(claim, text) and not re.search(cue, evidence)
               for claim, cue in _DRAFT_CHECKS):
            return "上一版引入了未授权的内容。仅写用户本人已经明确说过的事情，不推定责任，不添加未来行动或材料。"
    elif card.get("focus_shift") and policy["behavior"] == "listen":
        if (re.search(r"没(?:有)?(?:说话|出声|开口|吭声|发言)|一句(?:话)?(?:都|也)?没说", user_message)
                and not re.search(r"没说|没再|没能|说不|开口|说话|出声|没提|沉默|憋|咽|吭声|发言|安静|没讲|没把", text)):
            return "最新消息的重点是用户当时没有说出口。只接这件事，不猜原因，不退回上一个话题。"
        if (re.search(r"没人(?:替|帮|站|说|提|回应|开口)|没有人(?:替|帮|站|说|提|回应|开口)", text)
                and not re.search("没人|没有人|大家都没|谁也没", evidence)):
            return "仅回应用户最新描述的自身感受或行为，完全省去对其他人在场、发言或反应的推测。"
    return ""


async def _revise_if_needed(reply, messages, policy, history, user_message, model):
    reason = _needs_revision(reply, policy, history, user_message)
    card = (policy or {}).get("card") or {}
    if (not reason and reply and card.get("delivery") in ("weighing", "voice", "observation", "standard")
            and policy.get("behavior") in ("chat", "listen") and card.get("move") != "chat"):
        violation = _policy_violation(reply, policy)
        if violation in ("advice_not_allowed", "question_not_allowed"):
            reason = ("上次越过了用户的建议或提问边界。只针对用户讲过的一处具体细节自然接一句陈述，"
                      "省去行动指引、问句和规则说明，别编自己的经历。")
    if not reason:
        return reply, None
    # One bounded retry. Never include the faulty draft as a new source of facts.
    revised_messages = [*messages[:-1], {"role": "system", "content": reason}, messages[-1]]
    started = perf_counter()
    fixed, usage = await llm_client.chat(revised_messages, scene="reply_revision",
                                         model=model, temperature=0.25)
    if _needs_revision(fixed, policy, history, user_message):
        fixed = None
    return fixed or "", {"usage": usage, "success": bool(fixed) and not _policy_violation(fixed, policy), "reason": reason,
                         "grounding": reply_grounding.REASONS.get(reason),
                         "duration_ms": round((perf_counter() - started) * 1000)}


def _draft_history(history, policy, message):
    # A fresh outbound message must not turn the assistant's guesses into
    # requirements. Keep both sides when editing or explicitly adopting text.
    if (not (policy or {}).get("card", {}).get("recipient_draft")
            or re.search(r"你(?:说|提|写|给|建议)|刚才那|上面|上条|上一|照着|按这个|第二个|改写|润色|就按", message)):
        return history
    return [m for m in history or [] if m.get("role") == "user"]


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
        messages = _build_messages(emotion, user_message, _draft_history(history, policy, user_message), profile_text,
                                   intent, persona_id, strategy_text, length_text,
                                   knowledge_text, persona_memory_text, demonstration_text)
        reply, usage = await llm_client.chat(messages, scene="reply",
                                             model=used_model, temperature=0.75)
        if reply:
            reply, revision = await _revise_if_needed(
                reply, messages, policy, history, user_message, used_model)
            reply = role_card.edit_repetition(reply, (policy or {}).get("card"), recent_replies)
            violation = not reply or _policy_violation(reply, policy)
            extra = {"messages": messages} if include_messages else {}
            if revision:
                extra["revision"] = revision
            if violation:
                return (_fallback(persona_id, emotion, recent_replies or [], policy,
                                  user_message, persona_memory_events),
                        "template_degraded",
                        {"model": used_model, "usage": usage or {}, **extra,
                         "rejection": violation if reply else "empty_or_repeated"})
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
    messages = _build_messages(emotion, user_message, _draft_history(history, policy, user_message), profile_text,
                               intent, persona_id, strategy_text, length_text,
                               knowledge_text, persona_memory_text, demonstration_text)

    full_content = ""
    usage: dict = {}
    buffered = bool(policy and (policy.get("card", {}).get("one_sentence")
                               or policy.get("card", {}).get("fact_limits")
                               or policy.get("card", {}).get("stage") == "user_distance"
                               or not policy.get("allow_question", True)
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

    extra = {"messages": messages} if include_messages else {}
    if buffered:
        full_content, revision = await _revise_if_needed(
            full_content, messages, policy, history, user_message, used_model)
        if revision:
            extra["revision"] = revision
        full_content = role_card.edit_repetition(
            full_content, (policy or {}).get("card"), recent_replies)
    violation = not full_content or _policy_violation(full_content, policy)
    if violation:
        reply = _fallback(persona_id, emotion, recent_replies or [], policy,
                          user_message, persona_memory_events)
        extra["rejection"] = violation if full_content else "empty_or_repeated"
        yield {"type": "replace" if full_content and not buffered else "chunk", "content": reply}
        yield {"type": "done", "content": reply, "source": "template_degraded",
               "model": used_model, "usage": usage, **extra}
        return
    if buffered and full_content:
        yield {"type": "chunk", "content": full_content}
    yield {"type": "done", "content": full_content, "source": "llm",
           "model": used_model, "usage": usage, **extra}
