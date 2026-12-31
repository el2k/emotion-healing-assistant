# -*- coding: utf-8 -*-
"""对话服务：会话管理与消息处理主流程。

普通和流式对话共用 run_pipeline：
情绪分析（规则+LLM）→ 个人校准 → 意图识别 → 记忆与画像 → 会话轨迹策略 →
知识库检索 → 回复生成（LLM/模板）→ 落库 → 维基编译触发 → 链路追踪落库。

安全底线（不依赖 LLM 行为）：
- 命中危机信号时回复固定走 12356 危机干预模板（healing_templates），不经角色扮演；
- 会话消息、情绪档案和积分流水在同一事务提交。
"""
import json
import logging
from contextlib import aclosing

from sqlalchemy import case, func, update
from sqlalchemy.orm import Session

from .. import personas
from ..config import settings
from ..emotion import analyzer
from ..emotion import intent as intent_mod
from ..models import ChatSession, EmotionRecord, Message
from ..timeutil import utcnow
from . import dialog_flow, dialog_policy, emotion_service, llm_reply, llm_usage, profile_service, wiki_service
from . import demonstration_service, dialogue_engine, role_card, turn_plan
from . import knowledge_retrieval, knowledge_topics
from . import persona_memory_service, role_preferences
from .healing_templates import get_reply as crisis_reply
from .points_service import CHAT_COST, change_balance
from .tracer import (NODE_FALLBACK, NODE_FLOW, NODE_INTENT, NODE_KNOWLEDGE,
                     NODE_LLM_EMOTION, NODE_LLM_REPLY, NODE_MEMORY, NODE_PERSIST,
                     NODE_RULE_EMOTION, NODE_SEMANTIC, NODE_ROLE_MEMORY, NODE_ROLE_DEMO,
                     TraceRecorder)

logger = logging.getLogger(__name__)

IMAGE_ONLY_REPLY = "我看到你分享的图片啦，谢谢你愿意和我分享这一刻～如果它让你想到什么、或有什么感受，都可以说给我听。"


class ConversationUnavailable(Exception):
    """生成回复期间会话已删除。"""


class InsufficientPoints(Exception):
    """保存回复时积分低于所需余额。"""


def create_session(db: Session, user_id: int, title: str = "新的对话",
                   persona_id: str = "nuan") -> ChatSession:
    session = ChatSession(user_id=user_id, title=title or "新的对话",
                          persona_id=persona_id or "nuan")
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def list_sessions(db: Session, user_id: int) -> list[dict]:
    """会话列表（含消息数；消息数一次 group-by 聚合，不逐会话 COUNT）。"""
    counts = (db.query(Message.session_id, func.count(Message.id).label("message_count"))
              .join(ChatSession, ChatSession.id == Message.session_id)
              .filter(ChatSession.user_id == user_id)
              .group_by(Message.session_id).subquery())
    rows = (db.query(ChatSession, counts.c.message_count)
            .outerjoin(counts, counts.c.session_id == ChatSession.id)
            .filter(ChatSession.user_id == user_id)
            .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
            .all())
    result = []
    for s, message_count in rows:
        result.append({
            "id": s.id, "title": s.title,
            "persona_id": s.persona_id or "nuan",
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            "message_count": message_count or 0,
        })
    return result


def _message_detail(message: Message) -> dict:
    try:
        detail = json.loads(message.detail or "{}")
    except ValueError:
        return {}
    return detail if isinstance(detail, dict) else {}


def _latest_policy_state(db: Session, session_id: int) -> dict | None:
    """只读取当前会话最近一次已提交的助手状态；坏数据按新状态处理。"""
    message = (db.query(Message)
               .filter(Message.session_id == session_id, Message.role == "assistant")
               .order_by(Message.created_at.desc(), Message.id.desc()).first())
    if not message:
        return None
    state = _message_detail(message).get("policy_state")
    return state if isinstance(state, dict) else None


def list_messages(db: Session, session_id: int) -> list[dict]:
    msgs = (db.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all())
    result = []
    for m in msgs:
        detail = _message_detail(m)
        message = {
            "id": m.id, "role": m.role, "content": m.content,
            "msg_type": m.msg_type or "text", "image_url": m.image_url or "",
            "emotion_type": m.emotion_type, "emotion_score": m.emotion_score,
            "emotion_source": m.emotion_source,
            "high_risk": detail.get("high_risk") or [] if m.role == "user" else [],
            "trace_id": m.trace_id or "",   # assistant 消息的链路 ID（刷新后仍可查轨迹）
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        if m.role == "assistant":
            message.update(action=detail.get("action"), flow=detail.get("flow"))
        result.append(message)
    return result


def delete_session(db: Session, session_id: int) -> bool:
    s = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if not s:
        return False
    user_id = s.user_id
    persona_memory_service.delete_for_session(db, session_id)
    db.query(Message).filter(Message.session_id == session_id).delete()
    db.delete(s)
    db.commit()
    profile_service.invalidate_cache(user_id)
    return True


def _msg_detail(emotion: dict, intent: str) -> str:
    return json.dumps(
        {"hits": emotion.get("hits", []), "high_risk": emotion.get("high_risk", []),
         "suggestion": emotion.get("suggestion", ""), "intent": intent},
        ensure_ascii=False)


def _persist(db: Session, uid: int, session_id: int, content: str, msg_type: str,
             image_url: str, emotion: dict, intent: str, reply: str,
             trace_id: str, flow: dict, action: dict | None,
             policy_state: dict | None = None,
             persona_id: str | None = None, preference=None) -> tuple[Message, Message, str]:
    """准备一轮聊天的数据，调用方在组装响应后统一提交。"""
    balance = change_balance(db, uid, -CHAT_COST, "chat", f"会话 {session_id}")
    if balance is None:
        raise InsufficientPoints

    base = content.strip() or "[图片]"
    title = (base[:20] + "…") if len(base) > 20 else base
    updated = db.execute(
        update(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == uid)
        .values(updated_at=utcnow(),
                title=case((ChatSession.title == "新的对话", title), else_=ChatSession.title))
        .returning(ChatSession.id)
    ).scalar_one_or_none()
    if updated is None:
        raise ConversationUnavailable

    trigger = (content[:60] + "…") if len(content) > 60 else content
    user_msg = Message(
        session_id=session_id, role="user", content=content,
        msg_type=msg_type, image_url=image_url,
        emotion_type=emotion["emotion_type"], emotion_score=emotion["heal_score"],
        emotion_source=emotion.get("source", "rule"),
    )
    user_msg.detail = _msg_detail(emotion, intent)
    assistant_detail = {"flow": flow, "action": action}
    if policy_state is not None:
        assistant_detail["policy_state"] = policy_state
    assistant_msg = Message(session_id=session_id, role="assistant", content=reply,
                            trace_id=trace_id,
                            detail=json.dumps(assistant_detail, ensure_ascii=False))
    record = EmotionRecord(
        user_id=uid, session_id=session_id,
        emotion_type=emotion["emotion_type"],
        score=emotion.get("heal_score", 0.0),
        polarity=1 if emotion["polarity"] == "positive" else (
            -1 if emotion["polarity"] == "negative" else 0),
        source=emotion.get("source", "rule"), intent=intent, trigger=trigger,
        high_risk=bool(emotion.get("high_risk")),
        detail=json.dumps({"high_risk": emotion.get("high_risk", []),
                           "hits": emotion.get("hits", [])}, ensure_ascii=False),
    )
    db.add(record)
    db.flush()
    user_msg.emotion_record_id = record.id
    db.add_all([user_msg, assistant_msg])
    db.flush()
    memory_write = "none"
    if persona_id and not emotion.get("high_risk") and content.strip():
        if preference:
            memory_write = role_preferences.save(db, uid, persona_id, session_id, user_msg, preference)
        else:
            event = persona_memory_service.record_from_message(
                db, uid, persona_id, session_id, user_msg)
            if event:
                memory_write = "event"
    return user_msg, assistant_msg, memory_write


def _trigger_wiki_compile(db: Session, uid: int) -> None:
    try:
        from ..database import SessionLocal
        total = (db.query(Message)
                 .join(ChatSession, ChatSession.id == Message.session_id)
                 .filter(ChatSession.user_id == uid, Message.role == "user")
                 .count())
        wiki_service.maybe_compile_async(SessionLocal, uid, total)
    except Exception:  # noqa: BLE001
        logger.exception("触发记忆维基编译失败（不影响回复）")


async def run_pipeline(db: Session, uid: int, session_id: int, content: str,
                       msg_type: str = "text", image_url: str = "",
                       model: str | None = None, emit=None) -> dict:
    """处理一条用户消息的完整管线。

    emit：可选的异步回调，流式模式下用于向客户端实时下发 SSE 事件
      （"meta" / "chunk"）；非流式传 None，事件静默跳过。
    返回与历史版本一致的响应字典。
    """
    tracer = TraceRecorder(user_id=uid, session_id=session_id)
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != uid:
        raise ConversationUnavailable
    persona_id = session.persona_id or "nuan"
    db.rollback()  # 模型请求期间不占用数据库连接。

    async def _emit(event: dict) -> None:
        if emit is not None:
            await emit(event)

    # 1) 情绪分析：本地规则必跑 + LLM 增强（共用一次规则结果，避免重复扫描）
    with tracer.span(NODE_RULE_EMOTION, input_data={"text": content}) as span:
        rule_only = await analyzer.analyze(content, use_llm=False)
        span.output = {"emotion": rule_only["emotion_type"],
                       "polarity": rule_only["polarity"],
                       "heal_score": rule_only["heal_score"]}
    with tracer.span(NODE_LLM_EMOTION, input_data={"text": content, "model": model}) as span:
        emotion = await analyzer.analyze(content, model=model, rule_result=rule_only,
                                         use_llm=bool(content.strip()) and not rule_only["high_risk"])
        span.output = {"emotion": emotion["emotion_type"],
                       "polarity": emotion["polarity"],
                       "heal_score": emotion.get("heal_score"),
                       "high_risk": bool(emotion.get("high_risk")),
                       "source": emotion.get("source", "rule")}
        span.detail = {"model": emotion.get("llm_model", ""),
                       "tokens": (emotion.get("llm_usage") or {}).get("total_tokens")}
    # 1.1) 记录情绪分析的 token 消耗（LLM 来源时）
    if emotion.get("source") == "llm" and emotion.get("llm_model"):
        try:
            llm_usage.record(db, uid, emotion["llm_model"], "analyze",
                             emotion.get("llm_usage"), success=True, estimate_text=content)
        except Exception:
            db.rollback()
    # 1.2) 个人情绪校准（用用户历史纠正结果做个性化修正，不完全依赖模型）
    emotion, _calibration = emotion_service.apply_personal_calibration(
        db, uid, content, emotion)
    high_risk = bool(emotion.get("high_risk"))

    # 2) 意图识别（explain 附带判定过程：命中关键词与路径）
    with tracer.span(NODE_INTENT, input_data={"text": content, "high_risk": high_risk}) as span:
        span.output = intent_mod.explain(content, high_risk)
        intent = span.output["intent"]

    # 3) 多轮记忆上下文 + 长期画像（画像卡 + 记忆维基：让角色「记得你」）
    with tracer.span(NODE_MEMORY, input_data={"session": session_id,
                                              "history_limit": 12}) as span:
        memory_pilot = False
        if high_risk or (msg_type == "image" and not content.strip()):
            history, emotion_summary, prompt_card, wiki_text = [], "", "", ""
        else:
            history, emotion_summary = emotion_service.build_memory_context(db, uid, session_id)
            memory_pilot = (settings.PERSONA_MEMORY_READ_ENABLED
                            and settings.persona_enabled(persona_id, settings.PERSONA_MEMORY_PERSONAS))
            prompt_card = profile_service.build_prompt_card(
                db, uid, include_topics=not memory_pilot)
            wiki_text = wiki_service.build_wiki_prompt(
                db, uid, shared_only=memory_pilot)
        profile_text = "\n".join(x for x in (prompt_card, wiki_text) if x)
        span.output = {
            "history": [{"role": m.get("role"),
                         "content": (m.get("content") or "")[:40]}
                        for m in (history or [])],
            "emotion_summary_internal": emotion_summary or "",  # 内部摘要，未注入提示词
            "profile_card_injected": prompt_card or "",          # 实际注入 LLM 的画像卡
            "memory_wiki_injected": wiki_text or "",              # 实际注入 LLM 的记忆维基
            "summary": {
                "history_turns": len(history or []),
                "profile_len": len(profile_text or ""),
                "wiki_entries": len([l for l in (wiki_text or "").splitlines()
                                     if l.startswith("-")]) or (1 if wiki_text else 0),
            },
        }

    # 3.1) 会话级情绪轨迹与陪伴策略（连续低落 → 升级深度陪伴 + 去重）
    with tracer.span(NODE_SEMANTIC, input_data={"persona": persona_id}) as semantic_span:
        use_policy = (settings.DIALOG_POLICY_ENABLED
                      and settings.persona_enabled(persona_id, settings.DIALOG_POLICY_PERSONAS))
        decision = None
        next_policy_state = None
        personality = frame = None
        character_context = ""
        if use_policy:
            previous = _latest_policy_state(db, session_id)
            if not high_risk and content.strip():
                personality = dialogue_engine.profile(persona_id)
                if personality:
                    frame = dialogue_engine.interpret(content, history, previous, emotion)
                    if frame is None:
                        personality = None
        if frame:
            semantic_span.output = {
                "subject": frame.subject.kind.value, "intent": frame.communicative_intent.value,
                "source": frame.source, "relation": frame.context_relation.value,
                "focus_shift": frame.focus_shift, "possible_irony": dialogue_engine.masked(frame),
                "preference_shift": frame.preference_shift, "silence": frame.silence_requested,
            }
        else:
            semantic_span.output = {"skipped": "crisis" if high_risk else
                                    "image" if not content.strip() else "basic_policy"}
    with tracer.span(NODE_FLOW,
                     input_data={"emotion": emotion["emotion_type"],
                                 "intent": intent}) as span:
        trajectory = dialog_flow.compute_trajectory(db, session_id,
                                                    current_emotion=emotion)
        question_limited = False
        if use_policy:
            decision, next_policy_state = dialog_policy.decide(
                text=content, persona_id=persona_id, intent=intent,
                risks=emotion.get("high_risk") or (["high_risk"] if high_risk else []),
                emotion_type=emotion.get("emotion_type"), trajectory=trajectory,
                previous_state=previous, frame=frame,
                dialogue_act=emotion.get("dialogue_act") if settings.ROLE_CARDS_ENABLED else None,
                recent_replies=trajectory["recent_replies"],
                image_only=msg_type == "image" and not content.strip(),
            )
            if (decision["allow_question"] and next_policy_state.get("question_preference") != "allowed"
                    and role_preferences.prefers_no_questions(db, uid, persona_id)):
                decision["allow_question"] = False
                question_limited = True
            role_card.plan(persona_id, content, previous, decision, next_policy_state,
                           profile=personality, frame=frame)
            if personality and decision.get("card"):
                character_context = dialogue_engine.enrich(
                    personality, frame, content, previous or {}, next_policy_state, decision, history)
        # 持续低落时保留被动陪伴资源。主动求助只走本轮主题检索，避免叠加无关行动卡。
        offer_resource = (decision is not None and trajectory["level"] >= 2
                          and persona_id not in dialog_policy.PILOT_PERSONAS
                          and not decision.get("recipient_draft")
                          and decision["behavior"] == "listen"
                          and decision.get("reason") not in ("explicit_listen", "explicit_no_question")
                          and next_policy_state.get("advice_preference") != "declined"
                          and next_policy_state.get("question_preference") != "declined"
                          and decision.get("card", {}).get("move") != "quiet"
                          and not knowledge_topics.declines_resource(content))
        if decision is None or decision.get("action_kind") == "crisis" or offer_resource:
            action = dialog_flow.pick_action(trajectory, emotion)
        else:
            action = None
        if action and action.get("article"):
            article = dialog_flow.find_article(db, action["article"])
            if article:
                action["article_ref"] = article
        card = (decision or {}).get("card", {})
        if card.get("delivery"):
            strategy_text = turn_plan.render(decision, character_context, trajectory["recent_replies"])
        else:
            strategy_text = dialog_flow.strategy_prompt_text(trajectory, emotion, decision=decision)
            if card:
                if character_context:
                    strategy_text += "\n" + character_context
                strategy_text += "\n" + role_card.direction(card, trajectory["recent_replies"])
        length_text = dialog_flow.length_hint(
            intent, decision.get("behavior") if decision else None)
        if decision and decision.get("card", {}).get("move") == "quiet":
            length_text = "只需一句，最多 12 字。"
        elif decision and decision.get("card", {}).get("one_sentence"):
            length_text = "正文一句即可，不凑字数。"
        effective_intent = (decision or {}).get("effective_intent", intent)
        span.detail = {
            "persona": persona_id, "name": (personas.get(persona_id) or {}).get("name", persona_id),
            "initial_intent": intent, "effective_intent": effective_intent,
            "delivery": card.get("delivery"), "voice": card.get("voice"),
            "approach": card.get("approach"),
            "recipient_draft": card.get("recipient_draft", False),
            "feasibility": card.get("feasibility", False),
            "response_focus": card.get("response_focus"), "fact_limits": card.get("fact_limits", []),
            "engine": card.get("engine"), "card_version": card.get("version"),
            "stage": card.get("stage"), "move": card.get("move"),
            "stage_reason": card.get("stage_reason"), "stage_changed": card.get("stage_changed"),
            "behavior": (decision or {}).get("behavior"), "reason": (decision or {}).get("reason"),
            "allow_advice": (decision or {}).get("allow_advice"),
            "allow_question": (decision or {}).get("allow_question"),
            "question_limited_by_memory": question_limited,
            "one_sentence": card.get("one_sentence", False),
            "trend": {"label": trajectory["label"], "consecutive_neg": trajectory["consecutive_neg"]},
        }
        span.output = {"level": trajectory["level"], "label": trajectory["label"],
                       "consecutive_neg": trajectory["consecutive_neg"],
                       "dominant_emotion": trajectory["dominant_emotion"],
                       "action": action.get("title") if action else None,
                       "action_kind": action.get("kind") if action else None,
                       # 行动卡片关联的知识库文章（点击「阅读 ›」跳转的那篇）
                       "article_ref": ({"id": action["article_ref"]["id"],
                                        "title": action["article_ref"]["title"],
                                        "category": action["article_ref"]["category"],
                                        "searched_by": action.get("article")}
                                       if action and action.get("article_ref") else None),
                        "strategy_injected": strategy_text,
                        "length_hint": length_text,
                        "behavior": decision.get("behavior") if decision else None,
                        "policy_reason": decision.get("reason") if decision else None}

    with tracer.span(NODE_ROLE_MEMORY, input_data={"scope": "persona_events",
                                              "persona": persona_id}) as memory_span:
        preference = role_preferences.command(content) if not high_risk else None
        persona_memory_events = []
        if not high_risk and not (msg_type == "image" and not content.strip()):
            if not preference:
                persona_memory_events = persona_memory_service.retrieve(db, uid, persona_id, content)
                if not persona_memory_events and card.get("stage") != "user_distance":
                    persona_memory_events = role_preferences.retrieve(db, uid, persona_id, content)
        persona_memory_text = persona_memory_service.build_prompt(persona_memory_events)
        memory_span.output = {
            "event_ids": [event["event_id"] for event in persona_memory_events],
            "topics": [event["topic"] for event in persona_memory_events],
            "count": len(persona_memory_events),
            "preferences": sum(bool(event.get("preference")) for event in persona_memory_events),
            "preferences_withheld": card.get("stage") == "user_distance",
            "skipped": "crisis" if high_risk else "save_request" if preference else
                       "image" if not content.strip() else
                       "disabled" if not memory_pilot else None,
        }
    with tracer.span(NODE_ROLE_DEMO, input_data={"scope": "persona_demonstrations",
                                              "persona": persona_id}) as demo_span:
        demonstration_rows = []
        if decision is not None:
            demonstration_rows = demonstration_service.retrieve(
                persona_id, decision["behavior"], content, decision)
            if decision.get("card"):
                if (personality and settings.PERSONA_DEMO_ENABLED
                        and settings.persona_enabled(persona_id, settings.PERSONA_DEMO_PERSONAS)):
                    card = decision["card"]
                    if (card.get("fact_limits") or card["masked"] or card["focus_shift"] or card["one_sentence"] or card.get("stage") == "user_distance"
                            or card["move"] in ("space", "quiet")
                            or card["subject"] in ("mixed", "quoted", "fictional", "other")):
                        demonstration_rows = []
                    elif not demonstration_rows:
                        demonstration_rows = dialogue_engine.situation_examples(personality, decision, content)
                demonstration_rows = role_card.select_demo(
                    demonstration_rows, decision["card"], previous, next_policy_state)
        demonstration_text = demonstration_service.build_prompt(demonstration_rows)
        demo_span.output = {"demo_ids": [row["id"] for row in demonstration_rows],
                            "count": len(demonstration_rows)}

    # A policy decision owns eligibility. Only legacy callers use the old intent gate.
    with tracer.span(NODE_KNOWLEDGE,
                     input_data={"emotion": emotion["emotion_type"], "intent": effective_intent,
                                 "level": trajectory["level"]}) as span:
        if high_risk or preference or (msg_type == "image" and not content.strip()):
            kb = knowledge_retrieval.empty_result("跳过 · 本轮使用专用回复")
        elif decision is not None and not decision.get("kb"):
            if decision.get("recipient_draft") or card.get("delivery") == "draft":
                reason = "直接交付代写正文"
            elif decision["behavior"] == "listen":
                reason = "本轮只倾听，不主动提供方法"
            else:
                reason = "本轮对话无需外部资料"
            kb = knowledge_retrieval.empty_result(reason)
        else:
            kb = knowledge_retrieval.retrieve(
                db, emotion["emotion_type"], effective_intent, trajectory["level"],
                message=content if decision is not None else None)
        span.output = {key: kb[key] for key in ("hit", "status", "queries", "articles", "reason")}
        if kb["status"] in ("hit", "miss"):
            span.output["topic"] = knowledge_topics.feedback_topic(content)
    knowledge_prompt = kb["prompt"]

    flow = {key: trajectory[key] for key in
            ("level", "label", "consecutive_neg", "dominant_emotion")}
    if decision is not None:
        flow.update({
            "behavior": decision["behavior"], "reason": decision["reason"],
            "motion": decision["motion"], "persona_behavior": decision["persona_behavior"],
            "allow_advice": decision["allow_advice"],
            "allow_question": decision["allow_question"],
            "policy_version": decision["version"],
        })
        if decision.get("card"):
            flow["role_move"] = decision["card"]["move"]
            flow["card_version"] = decision["card"]["version"]
            if decision["card"].get("engine"):
                flow["engine_version"] = 3
                flow["relationship"] = decision["card"]["stage"]
                flow["event_subject"] = decision["card"]["subject"]
                flow["possible_irony"] = decision["card"]["masked"]
    db.rollback()

    # 4) 下发 meta 事件（流式模式：让前端先展示情绪标签与行动卡片）
    await _emit({"type": "meta",
                 "emotion": {
                     "emotion_type": emotion["emotion_type"],
                     "polarity": emotion["polarity"],
                     "heal_score": emotion["heal_score"],
                     "high_risk": emotion.get("high_risk", []),
                     "source": emotion.get("source", "rule"),
                     "intent": intent,
                 },
                 "user_message": {
                     "role": "user", "content": content,
                     "msg_type": msg_type, "image_url": image_url or "",
                     "emotion_type": emotion["emotion_type"],
                     "emotion_score": emotion["heal_score"],
                 },
                 "flow": flow,
                 "action": action})

    # 5) 生成回复（危机 → 固定 12356 模板；纯图片 → 固定文案；其余 LLM/角色模板）
    reply_usage: dict = {}
    with tracer.span(NODE_LLM_REPLY,
                     input_data={"user_message": content, "persona": persona_id,
                                 "model": model}) as span:
        if high_risk:
            # 安全底线：危机回复不交给角色扮演/LLM，固定使用危机干预模板
            reply = crisis_reply(emotion)
            reply_source = "template"
            span.input = {"user_message": content, "model": model,
                          "persona": persona_id, "crisis": True}
        elif preference:
            reply = role_preferences.acknowledge(persona_id, preference)
            reply_source = "template"
        elif msg_type == "image" and not content.strip():
            reply = IMAGE_ONLY_REPLY
            reply_source = "template"
            span.input = {"user_message": "", "model": model,
                          "persona": persona_id, "image_only": True}
        else:
            reply_options = dict(
                history=history, profile_text=profile_text,
                intent=effective_intent,
                persona_id=persona_id, recent_replies=trajectory["recent_replies"],
                strategy_text=strategy_text, length_text=length_text,
                model=model, include_messages=True, knowledge_text=knowledge_prompt,
                policy=decision, persona_memory_text=persona_memory_text,
                demonstration_text=demonstration_text,
                persona_memory_events=persona_memory_events,
            )
            if emit is not None:
                events = llm_reply.generate_stream(emotion, content, **reply_options)
                async with aclosing(events):
                    async for event in events:
                        if event["type"] in {"chunk", "replace"}:
                            await _emit(event)
                        else:
                            reply, reply_source = event["content"], event["source"]
                            reply_usage = {"model": event.get("model", ""),
                                           "usage": event.get("usage") or {},
                                           "messages": event.get("messages"),
                                           "revision": event.get("revision"),
                                           "rejection": event.get("rejection")}
            else:
                reply, reply_source, reply_usage = await llm_reply.generate(
                    emotion, content, **reply_options)
        span.output = {"reply": (reply or "")[:300], "source": reply_source}
        # 透出发给 LLM 的完整消息数组（含系统提示词/画像/历史）——打开黑盒
        if reply_usage.get("messages"):
            span.input = {"user_message": content, "model": model,
                          "persona": persona_id,
                          "messages": reply_usage["messages"]}
        elif reply_source == "template":
            span.input = span.input if span.input else {
                "user_message": content, "model": model,
                "persona": persona_id, "fallback": True}
        usage = reply_usage.get("usage") or {}
        revision = reply_usage.get("revision")
        if revision:
            span.output["revision"] = revision["reason"]
        route = ("crisis" if high_risk else "preference" if preference else
                 "image" if not content.strip() else "quiet" if card.get("move") == "quiet" else
                 "local" if reply_source == "template" else reply_source)
        span.detail = {"model": reply_usage.get("model", ""),
                       "tokens": usage.get("total_tokens"), "source": reply_source,
                       "route": route, "rejection": reply_usage.get("rejection")}
        if revision:
            span.detail["revision"] = {
                "duration_ms": revision.get("duration_ms"),
                "tokens": (revision.get("usage") or {}).get("total_tokens"),
                "accepted": reply_source == "llm",
            }
            if revision.get("grounding"):
                span.detail["revision"]["grounding"] = revision["grounding"]
    if high_risk and reply_source == "template":
        # 危机路径补一条降级节点，便于链路里看出回复来自安全模板而非 LLM
        with tracer.span(NODE_FALLBACK, input_data={"reason": "crisis_bottom_line"}) as sp:
            sp.output = {"reply": reply[:120]}

    # 5.1) 记录回复生成的 token 消耗
    if reply_usage.get("model"):
        try:
            if revision:
                llm_usage.record(db, uid, reply_usage["model"], "reply_revision",
                                 revision["usage"], success=revision["success"], estimate_text=reply)
            scene = "reply_stream" if emit is not None else "reply"
            llm_usage.record(db, uid, reply_usage["model"], scene,
                             reply_usage.get("usage"), success=True, estimate_text=reply)
        except Exception:
            db.rollback()

    # 6) 落库：用户消息 + 助手回复 + 情绪档案
    with tracer.span(NODE_PERSIST, input_data={"session": session_id}) as persist_span:
        user_msg, assistant_msg, memory_write = _persist(db, uid, session_id, content, msg_type,
                                            image_url, emotion, intent, reply,
                                            tracer.trace_id, flow, action, next_policy_state,
                                            persona_id, preference=preference)
        persist_span.output = {"user_msg_id": user_msg.id, "reply_msg_id": assistant_msg.id,
                               "memory_write": memory_write}

    result = {
        "user_message": {
            "id": user_msg.id, "role": "user", "content": content,
            "msg_type": msg_type, "image_url": image_url,
            "emotion_type": user_msg.emotion_type,
            "emotion_score": user_msg.emotion_score,
            "emotion_source": user_msg.emotion_source,
        },
        "reply": {
            "id": assistant_msg.id, "role": "assistant", "content": reply,
            "trace_id": tracer.trace_id,
        },
        "emotion": {
            "emotion_type": emotion["emotion_type"],
            "polarity": emotion["polarity"],
            "score": emotion["score"],
            "heal_score": emotion["heal_score"],
            "high_risk": emotion.get("high_risk", []),
            "source": emotion.get("source", "rule"),
            "hits": emotion.get("hits", []),
            "intent": intent,
            "calibration": emotion.get("calibration"),
        },
        "reply_source": reply_source,
        "degraded": reply_source == "template_degraded",  # True = LLM 故障走了降级
        "flow": flow,
        "action": action,
        "trace_id": tracer.trace_id,
    }
    db.commit()
    _trigger_wiki_compile(db, uid)
    tracer.flush(message_id=result["reply"]["id"])
    return result
