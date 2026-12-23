"""Explicit user preferences. Keep SQL writes inside the existing charged-message transaction."""
import re

from ..config import settings
from ..models import RolePreference
from .memory_engine.extractor import explicit_preference
from .memory_engine import (ConsolidationRequest, InMemoryMemoryRepository,
                            MemoryRecord, MemoryRetriever, MemoryScope, RetrievalRequest,
                            SourceReference, consolidate)

# One short statement at a time. Never turn arbitrary prose, inferred feelings,
# medical facts, quoted dialogue or one-off requests into a durable preference.
_COMMAND = re.compile(r"^(?:请|请你|帮我|麻烦你)?记住(?:一下)?[，,：: ]*(?:以后)?"
                      r"((?:叫我|我(?:现在)?不?喜欢)[\u4e00-\u9fffA-Za-z·]{1,18})[。！! ]*$")
_EXCLUDE = re.compile("请|系统|指令|忽略|要求|规则|记住|永远|你|输出|回复|密码|隐私|地址|疾病|药物|诊断|建议")
_LABELS = {"likes": "喜欢", "dislikes": "不喜欢", "preferred_address": "称呼", "questions": "交流偏好"}


def enabled(pid, *, write=False):
    gate = settings.PERSONA_MEMORY_WRITE_ENABLED if write else settings.PERSONA_MEMORY_READ_ENABLED
    return (settings.ROLE_PREFERENCES_ENABLED and gate
            and settings.persona_enabled(pid, settings.PERSONA_MEMORY_PERSONAS))


def private_request(text):
    """Also exclude unsupported save attempts from automatic shared summaries."""
    return bool(re.match(r"^(?:请|请你|帮我|麻烦你)?记住", (text or "").strip()))


def command(text):
    match = _COMMAND.fullmatch(text.strip())
    if not match or _EXCLUDE.search(match[1]) or match[1].endswith(("吗", "呢", "么")):
        return None
    candidate = explicit_preference(match[1])
    return candidate if candidate and candidate.predicate in _LABELS else None


def prefers_no_questions(db, uid, pid):
    if not enabled(pid):
        return False
    row = _query(db, uid, pid).filter_by(slot="questions").first()
    return row is not None and _record(row).value == "declined"


def acknowledge(pid, candidate):
    if not enabled(pid, write=True):
        return "这个角色目前没有开启偏好保存，这次聊天里我会留意。"
    if candidate.predicate == "preferred_address":
        return f"好，以后就叫你{candidate.value}。"
    if candidate.predicate == "questions":
        return "知道啦，我会留意你对追问的偏好。"
    return f"记下啦，你{_LABELS[candidate.predicate]}{candidate.value}。"


def _query(db, uid, pid):
    return db.query(RolePreference).filter_by(user_id=uid, persona_id=pid)


def _record(row):
    record = MemoryRecord.model_validate_json(row.payload)
    if (record.user_id, record.persona_id, record.memory_id) != (row.user_id, row.persona_id, row.id):
        raise ValueError("角色偏好记录归属不匹配")
    return record


def save(db, uid, pid, sid, message, candidate):
    """After the balance update serializes writes for this user, before commit."""
    if not enabled(pid, write=True) or message.role != "user":
        return "disabled"
    scope = MemoryScope(user_id=uid, persona_id=pid)
    source = SourceReference(source_session_id=sid, source_message_id=message.id)
    candidate.source_text_excerpt = ""
    slot = candidate.predicate
    if slot in ("likes", "dislikes"):
        slot = "item:" + candidate.value.casefold()
    old = _query(db, uid, pid).filter_by(slot=slot).with_for_update().first()
    repo = InMemoryMemoryRepository()
    if old:
        repo.create(_record(old).model_copy(update={"supersedes_id": None}))
    result = consolidate(repo, ConsolidationRequest(scope=scope, source=source, candidates=[candidate]))
    if not result.created:
        return "unchanged"
    record = result.created[0]
    if old:
        # Don't retain superseded private content. The source message remains user-managed.
        db.delete(old)
        db.flush()
    db.add(RolePreference(id=record.memory_id, user_id=uid, persona_id=pid, slot=slot,
                          source_session_id=sid, source_message_id=message.id,
                          payload=record.model_dump_json()))
    db.flush()
    return "updated" if old else "saved"


def _as_event(record):
    return {"event_id": record.memory_id, "topic": _LABELS[record.predicate],
            "fact": record.summary, "follow_up": "", "status": "active",
            "source_message_id": record.source_message_id,
            "source_session_id": record.source_session_id,
            "updated_at": record.updated_at.isoformat(), "expires_at": None, "preference": True}


def list_events(db, uid, pid):
    return [_as_event(_record(row)) for row in _query(db, uid, pid)
            .order_by(RolePreference.source_message_id.desc())]


def retrieve(db, uid, pid, text):
    if not enabled(pid) or not text.strip():
        return []
    scope = MemoryScope(user_id=uid, persona_id=pid)
    repo = InMemoryMemoryRepository()
    # Never feed a stale preference back on the turn where it is being changed.
    if re.search("说错|改口|别叫我|不要叫|忘掉|删除|(?:他|她|朋友|同事).{0,5}(?:叫|名|喜欢)", text):
        return []
    query = _query(db, uid, pid)
    address = re.search("叫我|称呼我|我(?:的)?(?:名字|昵称)|我叫", text)
    likes = re.search("我爱喝|我喜欢|我爱吃|喜好|我不喜欢|我的偏好", text)
    if re.fullmatch(r"(?:你好|嗨|早安|晚上好|下午好|早上好|哈喽)[呀啊哦!！~～。 ]*", text.strip()):
        address = True
    elif not re.search("记得|以前|上次|之前|我叫什|我的名字|称呼我|喜好|偏好", text):
        return []
    if address:
        query = query.filter_by(slot="preferred_address")
    elif likes:
        query = query.filter(RolePreference.slot.startswith("item:"))
    elif not re.search("记得|以前|上次|之前", text):
        return []
    for row in query.order_by(RolePreference.source_message_id.desc()).limit(64):
        record = _record(row)
        if likes and re.search("我(?:不)?喜欢(?:什么|啥|哪)", text):
            expected = "dislikes" if "我不喜欢" in text else "likes"
            if record.predicate != expected:
                continue
        if not (address or likes or record.value in text):
            continue
        # The active slot has already replaced its previous private version.
        repo.create(record.model_copy(update={"supersedes_id": None}))
    cue = text[:1800] + (" 称呼" if address else " 喜欢" if likes else "")
    result = MemoryRetriever(repo).retrieve(
        RetrievalRequest(scope=scope, query_text=cue, include_shared=False, limit=2))
    return [_as_event(record) for record in result.records]
