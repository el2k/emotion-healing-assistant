# -*- coding: utf-8 -*-
"""对话服务：会话管理与消息处理主流程。

send_user_message / stream_user_message 共用同一条管线 run_pipeline：
情绪分析（规则+LLM）→ 个人校准 → 意图识别 → 记忆与画像 → 会话轨迹策略 →
知识库检索 → 回复生成（LLM/模板）→ 落库 → 维基编译触发 → 链路追踪落库。

安全底线（不依赖 LLM 行为）：
- 命中危机信号时回复固定走 12356 危机干预模板（healing_templates），不经角色扮演；
- 消息未生成/管线异常时，路由层负责把预扣的积分退还给用户。
"""
import json
import logging

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..emotion import analyzer
from ..emotion import intent as intent_mod
from ..models import ChatSession, EmotionRecord, Message
from .. import personas
from . import dialog_flow, emotion_service, llm_reply, llm_usage, profile_service, wiki_service
from . import knowledge_retrieval
from .healing_templates import get_reply as crisis_reply
from .tracer import (NODE_FALLBACK, NODE_FLOW, NODE_INTENT, NODE_KNOWLEDGE,
                     NODE_LLM_EMOTION, NODE_LLM_REPLY, NODE_MEMORY, NODE_PERSIST,
                     NODE_RULE_EMOTION, TraceRecorder)

logger = logging.getLogger(__name__)

IMAGE_ONLY_REPLY = "我看到你分享的图片啦，谢谢你愿意和我分享这一刻～如果它让你想到什么、或有什么感受，都可以说给我听。"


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
    rows = (db.query(ChatSession)
            .filter(ChatSession.user_id == user_id)
            .order_by(ChatSession.updated_at.desc())
            .all())
    if not rows:
        return []
    counts = dict(
        db.query(Message.session_id, func.count(Message.id))
        .filter(Message.session_id.in_([s.id for s in rows]))
        .group_by(Message.session_id)
        .all())
    result = []
    for s in rows:
        result.append({
            "id": s.id, "title": s.title,
            "persona_id": s.persona_id or "nuan",
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            "message_count": counts.get(s.id, 0),
        })
    return result


def _high_risk_of(m: Message) -> list:
    """用户消息是否命中危机信号（存于 detail JSON；供前端在重开会话时恢复危机提示）。"""
    if m.role != "user" or not m.detail:
        return []
    try:
        return json.loads(m.detail).get("high_risk") or []
    except (ValueError, AttributeError):
        return []


def list_messages(db: Session, session_id: int) -> list[dict]:
    msgs = (db.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all())
    return [
        {
            "id": m.id, "role": m.role, "content": m.content,
            "msg_type": m.msg_type or "text", "image_url": m.image_url or "",
            "emotion_type": m.emotion_type, "emotion_score": m.emotion_score,
            "emotion_source": m.emotion_source,
            "high_risk": _high_risk_of(m),
            "trace_id": m.trace_id or "",   # assistant 消息的链路 ID（刷新后仍可查轨迹）
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in msgs
    ]


def delete_session(db: Session, session_id: int) -> bool:
    s = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if not s:
        return False
    db.query(Message).filter(Message.session_id == session_id).delete()
    db.delete(s)
    db.commit()
    return True


def _msg_detail(emotion: dict, intent: str) -> str:
    return json.dumps(
        {"hits": emotion.get("hits", []), "high_risk": emotion.get("high_risk", []),
         "suggestion": emotion.get("suggestion", ""), "intent": intent},
        ensure_ascii=False)


def _persist(db: Session, uid: int, session_id: int, content: str, msg_type: str,
             image_url: str, emotion: dict, intent: str, reply: str,
             trace_id: str) -> tuple[Message, Message]:
    """用户消息 + 助手回复 + 情绪档案一次性落库。"""
    trigger = (content[:60] + "…") if len(content) > 60 else content
    user_msg = Message(
        session_id=session_id, role="user", content=content,
        msg_type=msg_type, image_url=image_url,
        emotion_type=emotion["emotion_type"], emotion_score=emotion["heal_score"],
        emotion_source=emotion.get("source", "rule"),
    )
    user_msg.detail = _msg_detail(emotion, intent)
    assistant_msg = Message(session_id=session_id, role="assistant", content=reply,
                            trace_id=trace_id)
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
    db.add_all([user_msg, assistant_msg, record])

    session = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if session and session.title == "新的对话":
        base = content if content else ("[图片]" if msg_type == "image" else "新的对话")
        session.title = (base[:20] + "…") if len(base) > 20 else base
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    return user_msg, assistant_msg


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
        emotion = await analyzer.analyze(content, model=model,
                                         rule_result=rule_only)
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
        intent = intent_mod.detect(content, high_risk)
        span.output = intent_mod.explain(content, high_risk)

    # 3) 多轮记忆上下文 + 长期画像（画像卡 + 记忆维基：让角色「记得你」）
    with tracer.span(NODE_MEMORY, input_data={"session": session_id,
                                              "history_limit": 12}) as span:
        history, emotion_summary = emotion_service.build_memory_context(db, uid, session_id)
        prompt_card = profile_service.build_prompt_card(db, uid)
        wiki_text = wiki_service.build_wiki_prompt(db, uid)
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
    with tracer.span(NODE_FLOW,
                     input_data={"emotion": emotion["emotion_type"],
                                 "intent": intent}) as span:
        trajectory = dialog_flow.compute_trajectory(db, session_id,
                                                    current_emotion=emotion)
        action = dialog_flow.pick_action(trajectory, emotion)
        if action and action.get("article"):
            article = dialog_flow.find_article(db, action["article"])
            if article:
                action["article_ref"] = article
        strategy_text = dialog_flow.strategy_prompt_text(trajectory, emotion)
        length_text = dialog_flow.length_hint(intent)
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
                       "length_hint": length_text}

    # 3.2) 知识库检索（轻量 RAG）：求助或连续负向时检索段落注入提示词
    with tracer.span(NODE_KNOWLEDGE,
                     input_data={"emotion": emotion["emotion_type"], "intent": intent,
                                 "level": trajectory["level"]}) as span:
        kb = knowledge_retrieval.retrieve(db, emotion["emotion_type"], intent,
                                          trajectory["level"])
        span.output = {"hit": kb["hit"],
                       "queries": kb["queries"],
                       "articles": [{"id": a["id"], "title": a["title"],
                                     "category": a["category"], "keyword": a["keyword"],
                                     "section": a["section"]}
                                    for a in kb["articles"]],
                       "reason": kb.get("reason", "")}
    knowledge_prompt = kb["prompt"]

    # 3.3) 会话所属角色
    session = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    persona_id = session.persona_id if session else "nuan"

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
                 "flow": {"level": trajectory["level"], "label": trajectory["label"],
                          "consecutive_neg": trajectory["consecutive_neg"]},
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
        elif msg_type == "image" and not content.strip():
            reply = IMAGE_ONLY_REPLY
            reply_source = "template"
            span.input = {"user_message": "", "model": model,
                          "persona": persona_id, "image_only": True}
        else:
            if emit is not None:
                # 流式：逐字下发 chunk；产物与参数在 done 事件里取
                full_reply, reply_source, reply_usage = "", "template", {}
                async for event in llm_reply.generate_stream(
                        emotion, content, history=history, profile_text=profile_text,
                        intent=intent, persona_id=persona_id,
                        recent_replies=trajectory["recent_replies"],
                        strategy_text=strategy_text, length_text=length_text,
                        model=model, include_messages=True,
                        knowledge_text=knowledge_prompt):
                    if event["type"] == "chunk":
                        full_reply += event["content"]
                        await _emit({"type": "chunk", "content": event["content"]})
                    else:
                        full_reply = event["content"]
                        reply_source = event["source"]
                        reply_usage = {"model": event.get("model", ""),
                                       "usage": event.get("usage") or {},
                                       "messages": event.get("messages")}
                reply = full_reply
            else:
                reply, reply_source, reply_usage = await llm_reply.generate(
                    emotion, content, history=history, profile_text=profile_text,
                    intent=intent, persona_id=persona_id,
                    recent_replies=trajectory["recent_replies"],
                    strategy_text=strategy_text, length_text=length_text,
                    model=model, include_messages=True,
                    knowledge_text=knowledge_prompt)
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
        span.detail = {"model": reply_usage.get("model", ""),
                       "tokens": usage.get("total_tokens"),
                       "source": reply_source}
    if high_risk and reply_source == "template":
        # 危机路径补一条降级节点，便于链路里看出回复来自安全模板而非 LLM
        with tracer.span(NODE_FALLBACK, input_data={"reason": "crisis_bottom_line"}) as sp:
            sp.output = {"reply": reply[:120]}

    # 5.1) 记录回复生成的 token 消耗
    if reply_usage.get("model"):
        try:
            scene = "reply_stream" if emit is not None else "reply"
            llm_usage.record(db, uid, reply_usage["model"], scene,
                             reply_usage.get("usage"), success=True, estimate_text=reply)
        except Exception:
            db.rollback()

    # 6) 落库：用户消息 + 助手回复 + 情绪档案
    with tracer.span(NODE_PERSIST, input_data={"session": session_id}) as persist_span:
        user_msg, assistant_msg = _persist(db, uid, session_id, content, msg_type,
                                           image_url, emotion, intent, reply,
                                           tracer.trace_id)
        persist_span.output = {"user_msg_id": user_msg.id, "reply_msg_id": assistant_msg.id}

    # 7) 记忆维基编译（每 EXTRACT_EVERY 条用户消息触发一次，后台执行，不阻塞回复）
    _trigger_wiki_compile(db, uid)

    # 8) 链路追踪异步落库（关联本次回复消息，不阻塞响应）
    tracer.flush(message_id=assistant_msg.id)

    return {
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
        "flow": {
            "level": trajectory["level"],
            "label": trajectory["label"],
            "consecutive_neg": trajectory["consecutive_neg"],
            "dominant_emotion": trajectory["dominant_emotion"],
        },
        "action": action,
        "trace_id": tracer.trace_id,
    }


async def send_user_message(db: Session, user_id: int, session_id: int,
                            content: str, msg_type: str = "text",
                            image_url: str = "", model: str | None = None) -> dict:
    """非流式入口：处理用户消息并返回完整响应（含 trace_id 供前端透明化查看）。"""
    return await run_pipeline(db, user_id, session_id, content, msg_type,
                              image_url, model, emit=None)
