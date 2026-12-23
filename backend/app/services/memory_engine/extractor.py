# -*- coding: utf-8 -*-
"""无外部依赖的保守规则提取器。

只处理当前用户明确陈述。任何无法确认主语、语境或敏感级别的内容都选择跳过；
这里不调用 LLM，也不把角色回复、示范文本或情绪识别结果升级为长期事实。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .schemas import (
    ChangeOperation,
    utc_now,
    DialogueTurn,
    ExtractionRequest,
    MemoryCandidate,
    MemoryType,
    SessionSummaryRequest,
)

_CN_TZ = timezone(timedelta(hours=8))
_QUOTE_RE = re.compile(r"[“「『\"](.*?)[”」』\"]")
_CLAUSE_SPLIT_RE = re.compile(r"[，。！？；\n,.!?;]+")
_HYPOTHETICAL_RE = re.compile(
    r"如果|要是|假如|假设|万一|可能|也许|或许|估计|担心|害怕|会不会|是否|怎么办|梦见|想象"
)
_JOKE_RE = re.compile(r"开玩笑|逗你|哈哈|呵呵|假的|编造|随口一说|一本正经地胡说")
_QUOTED_SPEECH_RE = re.compile(r"(?:他|她|朋友|同事|别人|对方)(?:说|问|告诉我)|转述|引用")
_SENSITIVE_RE = re.compile(
    r"身份证|银行卡|银行账号|密码|验证码|手机号|手机号码|详细地址|家庭住址|"
    r"抑郁症|焦虑症|双相|精神分裂|确诊|病史|自杀|自残"
)
_CORRECTION_RE = re.compile(r"说错|更正|纠正|改到|改为|改在|刚才不是")
_NEGATED_CANCEL_RE = re.compile(r"(?:没有|没|未|并非|不是).{0,5}(?:取消|黄了)")
_THIRD_PARTY_PREFIX_RE = re.compile(
    r"^我(?:的)?(?:朋友|同事|同学|家人|妈妈|爸爸|父母|男朋友|女朋友|老公|老婆|领导|主管)"
)
_EVENT_WORDS = (
    "面试", "考试", "答辩", "述职", "汇报", "旅行", "旅游", "出差", "搬家", "入职",
)
_WEEKDAYS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_OCCUPATIONS = (
    "程序员|工程师|设计师|产品经理|会计|律师|销售|公务员|研究员|研究生|本科生|"
    "老师|医生|护士|上班族|自由职业者|创业者|学生|实习生"
)
_RELATIONS = (
    "同事|朋友|同学|妈妈|爸爸|母亲|父亲|男朋友|女朋友|老公|老婆|伴侣|室友|闺蜜|"
    "哥哥|姐姐|弟弟|妹妹|导师|老板|领导|主管"
)


def _excerpt(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:240]


def _safe_clause(clause: str) -> bool:
    """引用已在分句前移除；其余不可信或敏感语境整句跳过。"""
    if not clause or clause.endswith(("吗", "？", "?")):
        return False
    if _HYPOTHETICAL_RE.search(clause) or _JOKE_RE.search(clause):
        return False
    if _QUOTED_SPEECH_RE.search(clause) or _SENSITIVE_RE.search(clause):
        return False
    return True


def _candidate(
    memory_type: MemoryType,
    subject: str,
    predicate: str,
    value: str,
    summary: str,
    excerpt: str,
    *,
    confidence: float = 0.95,
    importance: float = 0.65,
    operation: ChangeOperation = ChangeOperation.ASSERT,
    occurred_at: datetime | None = None,
    valid_until: datetime | None = None,
    persist: bool = True,
) -> MemoryCandidate:
    return MemoryCandidate(
        memory_type=memory_type,
        subject=subject,
        predicate=predicate,
        value=value[:500],
        summary=summary[:500],
        source_text_excerpt=excerpt,
        confidence=confidence,
        importance=importance,
        operation=operation,
        occurred_at=occurred_at,
        valid_until=valid_until,
        persist=persist,
    )


def _event_topic(text: str) -> str:
    for word in _EVENT_WORDS:
        if word in text:
            return "旅游" if word == "旅行" else word
    return ""


def _is_self_event(clause: str) -> bool:
    if _THIRD_PARTY_PREFIX_RE.search(clause):
        return False
    topic = _event_topic(clause)
    if not topic:
        return False
    prefix = clause.split(topic, 1)[0]
    if re.search(r"朋友|同事|同学|妈妈|爸爸|他|她|别人|对方", prefix):
        return False
    # “我下周要面试”和省略主语的“面试取消了”均可；其他主语不明确的不记。
    return clause.startswith("我") or clause.startswith(topic) or clause.startswith(f"我的{topic}")


def _parse_temporal(text: str, now: datetime) -> tuple[datetime, str] | None:
    """解析常见中文日期；未给具体时间时使用 09:00，仅作为排序/过期参考。"""
    local_now = now.astimezone(_CN_TZ)
    today = local_now.date()
    day = None
    display = ""

    full_date = re.search(r"(?:(20\d{2})年)?(\d{1,2})月(\d{1,2})[日号]", text)
    if full_date:
        year = int(full_date.group(1)) if full_date.group(1) else local_now.year
        try:
            day = datetime(year, int(full_date.group(2)), int(full_date.group(3))).date()
        except ValueError:
            return None
        if not full_date.group(1) and day < today - timedelta(days=1):
            day = day.replace(year=year + 1)
        display = day.isoformat()
    elif "后天" in text:
        day = today + timedelta(days=2)
        display = day.isoformat()
    elif "明天" in text:
        day = today + timedelta(days=1)
        display = day.isoformat()
    elif "昨天" in text:
        day = today - timedelta(days=1)
        display = day.isoformat()
    elif "今天" in text or "今日" in text:
        day = today
        display = day.isoformat()
    else:
        next_week = re.search(r"下(?:周|星期)([一二三四五六日天])?", text)
        this_week = re.search(r"(?:本|这)(?:周|星期)([一二三四五六日天])?", text)
        plain_week = re.search(r"(?:周|星期)([一二三四五六日天])", text)
        if next_week:
            monday = today + timedelta(days=7 - today.weekday())
            weekday = _WEEKDAYS[next_week.group(1)] if next_week.group(1) else 0
            day = monday + timedelta(days=weekday)
            display = day.isoformat() if next_week.group(1) else f"{day.isoformat()}当周"
        elif this_week:
            monday = today - timedelta(days=today.weekday())
            weekday = _WEEKDAYS[this_week.group(1)] if this_week.group(1) else 0
            day = monday + timedelta(days=weekday)
            display = day.isoformat() if this_week.group(1) else f"{day.isoformat()}当周"
        elif plain_week:
            weekday = _WEEKDAYS[plain_week.group(1)]
            delta = (weekday - today.weekday()) % 7
            day = today + timedelta(days=delta)
            display = day.isoformat()

    if day is None:
        return None
    hour = 9
    if "下午" in text:
        hour = 14
    elif "晚上" in text or "今晚" in text:
        hour = 19
    elif "中午" in text:
        hour = 12
    local_dt = datetime(day.year, day.month, day.day, hour, tzinfo=_CN_TZ)
    return local_dt.astimezone(timezone.utc), display


def _scheduled_event_candidates(
    topic: str,
    text: str,
    now: datetime,
    operation: ChangeOperation,
) -> list[MemoryCandidate]:
    parsed = _parse_temporal(text, now)
    if not parsed:
        return []
    occurred_at, display = parsed
    prefix = "用户更正：" if operation == ChangeOperation.CORRECT else "用户明确提到："
    excerpt = _excerpt(text)
    subject = f"event:{topic}"
    return [
        _candidate(
            MemoryType.EVENT, subject, "scheduled_for", display,
            f"{prefix}{topic}时间为{display}", excerpt,
            importance=0.75, operation=operation, occurred_at=occurred_at,
            valid_until=occurred_at + timedelta(days=7),
        ),
        _candidate(
            MemoryType.OPEN_LOOP, subject, "scheduled_for", display,
            f"待跟进：{topic}时间为{display}；之后可在相关时关心进展，无需强行追问", excerpt,
            importance=0.82, operation=operation, occurred_at=occurred_at,
            valid_until=occurred_at + timedelta(days=7),
        ),
    ]


def _event_candidates(
    clause: str,
    now: datetime,
    operation: ChangeOperation,
) -> list[MemoryCandidate]:
    topic = _event_topic(clause)
    if not topic or not _is_self_event(clause):
        return []
    excerpt = _excerpt(clause)
    subject = f"event:{topic}"

    if ("取消" in clause or "黄了" in clause) and not _NEGATED_CANCEL_RE.search(clause):
        return [
            _candidate(
                MemoryType.EVENT, subject, "lifecycle", "cancelled",
                f"用户明确说明：{topic}安排已取消", excerpt,
                importance=0.76, operation=ChangeOperation.CANCEL,
                occurred_at=now, valid_until=now + timedelta(days=90),
            ),
            _candidate(
                MemoryType.OPEN_LOOP, subject, "lifecycle", "cancelled",
                f"{topic}待跟进已取消", excerpt,
                importance=0.76, operation=ChangeOperation.CANCEL,
                occurred_at=now, persist=False,
            ),
        ]

    outcome = ""
    if re.search(r"通过了|通过啦|成功|拿到\s*offer", clause, re.IGNORECASE):
        outcome = "passed"
    elif re.search(r"没通过|未通过|没有通过|没过|失败了", clause):
        outcome = "failed"
    if outcome:
        label = "已通过" if outcome == "passed" else "未通过"
        return [
            _candidate(
                MemoryType.EVENT, subject, "outcome", outcome,
                f"用户明确说明：{topic}{label}", excerpt,
                importance=0.8, operation=ChangeOperation.COMPLETE,
                occurred_at=now, valid_until=now + timedelta(days=90),
            ),
            _candidate(
                MemoryType.OPEN_LOOP, subject, "lifecycle", "completed",
                f"{topic}待跟进已有结果", excerpt,
                importance=0.8, operation=ChangeOperation.COMPLETE,
                occurred_at=now, persist=False,
            ),
        ]

    if _parse_temporal(clause, now) and re.search(
        r"要|准备|即将|得|去|参加|有|改到|改为|改在|面试|考试", clause
    ):
        return _scheduled_event_candidates(topic, clause, now, operation)
    return []


def _last_employer(history: list[DialogueTurn]) -> str:
    pattern = re.compile(r"我(?:现在|目前)?在([^，。！？；\s]{2,30}?)(?:上班|工作)")
    for turn in reversed(history):
        if turn.role != "user":
            continue
        cleaned = _QUOTE_RE.sub("，", turn.content)
        match = pattern.search(cleaned)
        if match:
            return match.group(1)
    return "此前任职单位"


def _fact_candidates(
    clause: str,
    history: list[DialogueTurn],
    now: datetime,
    operation: ChangeOperation,
) -> list[MemoryCandidate]:
    excerpt = _excerpt(clause)
    found: list[MemoryCandidate] = []

    match = re.search(r"(?:^|\s)我叫([\u4e00-\u9fffA-Za-z0-9·_\-]{1,16})$", clause)
    if match:
        found.append(_candidate(
            MemoryType.USER_FACT, "user", "name", match.group(1),
            f"用户姓名是{match.group(1)}", excerpt, importance=0.85, operation=operation,
        ))
    match = re.search(r"^(?:请|可以)?叫我([\u4e00-\u9fffA-Za-z0-9·_\-]{1,16})$", clause)
    if match:
        found.append(_candidate(
            MemoryType.USER_FACT, "user", "preferred_address", match.group(1),
            f"用户希望被称呼为{match.group(1)}", excerpt, importance=0.9, operation=operation,
        ))
    match = re.search(rf"^我(?:现在)?是(?:一名|一个)?({_OCCUPATIONS})(?:了)?$", clause)
    if match:
        found.append(_candidate(
            MemoryType.USER_FACT, "user", "occupation", match.group(1),
            f"用户当前职业/身份是{match.group(1)}", excerpt, importance=0.75, operation=operation,
        ))
    match = re.search(r"^我(?:现在|目前)?(?:住在|生活在|定居在)([\u4e00-\u9fffA-Za-z]{2,20})$", clause)
    if match:
        found.append(_candidate(
            MemoryType.USER_FACT, "user", "city", match.group(1),
            f"用户当前居住在{match.group(1)}", excerpt, importance=0.68, operation=operation,
        ))

    ended = re.search(r"^我(?:已经|现在|目前)?(?:不再|不在|离开了)([^，。！？；\s]{1,30}?)(?:了)?$", clause)
    resigned = bool(re.search(r"^我(?:已经|刚|现在)?离职了", clause))
    if ended or resigned:
        company = ended.group(1) if ended else "此前任职单位"
        if company in {"那家公司", "这家公司", "那里", "那儿", "原来的公司", "原公司"}:
            company = _last_employer(history)
        found.append(_candidate(
            MemoryType.USER_FACT, "user", "works_at", f"not_at:{company}",
            f"用户明确表示：已不在{company}任职；旧任职信息不再是当前事实", excerpt,
            importance=0.82, operation=ChangeOperation.CORRECT,
        ))
    else:
        match = re.search(r"^我(?:现在|目前)?在([^，。！？；\s]{2,30}?)(?:上班|工作)$", clause)
        if match:
            company = match.group(1)
            found.append(_candidate(
                MemoryType.USER_FACT, "user", "works_at", company,
                f"用户当前在{company}任职", excerpt, importance=0.76, operation=operation,
            ))

    match = re.search(rf"([\u4e00-\u9fffA-Za-z]{{1,12}})是(?:我|我的)({_RELATIONS})$", clause)
    if match and match.group(1) not in {"他", "她", "它", "这个人", "那个人"}:
        name, relation = match.group(1), match.group(2)
        found.append(_candidate(
            MemoryType.RELATIONSHIP, f"person:{name}", "relationship", relation,
            f"用户明确说明：{name}是用户的{relation}", excerpt, importance=0.72, operation=operation,
        ))
    match = re.search(rf"^我(?:的)?({_RELATIONS})(?:叫|是)([\u4e00-\u9fffA-Za-z]{{1,12}})$", clause)
    if match and match.group(2) not in {"他", "她", "它", "这个人", "那个人"}:
        relation, name = match.group(1), match.group(2)
        found.append(_candidate(
            MemoryType.RELATIONSHIP, f"person:{name}", "relationship", relation,
            f"用户明确说明：{name}是用户的{relation}", excerpt, importance=0.72, operation=operation,
        ))
    return found


def _preference_candidates(
    clause: str,
    operation: ChangeOperation,
) -> list[MemoryCandidate]:
    excerpt = _excerpt(clause)
    found: list[MemoryCandidate] = []
    is_self = clause.startswith("我")
    is_directive = bool(re.match(r"^(?:别|不要|不需要|请|可以|直接说)", clause))
    if (is_self or is_directive) and re.search(
        r"别给我建议|不要给我建议|我不(?:喜欢|想要)(?:被)?给建议|不需要建议", clause
    ):
        found.append(_candidate(
            MemoryType.PREFERENCE, "communication", "advice", "declined",
            "用户明确表示：不希望被主动给建议", excerpt, importance=0.95, operation=operation,
        ))
    if (is_self or is_directive) and re.search(
        r"不喜欢被追问|别追问|不要追问|少问问题|不想被追问", clause
    ):
        found.append(_candidate(
            MemoryType.PREFERENCE, "communication", "questions", "declined",
            "用户明确表示：不喜欢被连续追问", excerpt, importance=0.95, operation=operation,
        ))
    if is_self and re.search(r"(?<!不)(?:喜欢被追问|可以追问|可以多问|愿意被追问)", clause):
        found.append(_candidate(
            MemoryType.PREFERENCE, "communication", "questions", "allowed",
            "用户明确表示：可以适度追问", excerpt, importance=0.85, operation=operation,
        ))
    if (is_self or is_directive) and re.search(r"直接说|别绕弯子|不要绕弯子", clause):
        found.append(_candidate(
            MemoryType.PREFERENCE, "communication", "style", "direct",
            "用户明确表示：偏好直接沟通", excerpt, importance=0.8, operation=operation,
        ))

    # 通用喜好放在沟通偏好后，避免“我不喜欢被追问”被写成普通物品偏好。
    if found and re.search(r"被追问|建议|绕弯子|直接说", clause):
        return found
    match = re.search(r"^我(?:现在|很|最|特别)?喜欢([^，。！？；]{1,30}?)了?$", clause)
    if match and not re.search(r"我喜欢(?:你|你们)$", clause):
        value = match.group(1)
        found.append(_candidate(
            MemoryType.PREFERENCE, "user", "likes", value,
            f"用户明确说喜欢{value}", excerpt, importance=0.62, operation=operation,
        ))
    match = re.search(r"^我(?:现在|已经|很|最|特别)?(?:不喜欢|讨厌|受不了)([^，。！？；]{1,30}?)了?$", clause)
    if match:
        value = match.group(1)
        found.append(_candidate(
            MemoryType.PREFERENCE, "user", "dislikes", value,
            f"用户明确说不喜欢{value}", excerpt, importance=0.68, operation=operation,
        ))
    return found


def explicit_preference(text: str) -> MemoryCandidate | None:
    """One unquoted opt-in clause. Reuse the same filters as candidate extraction."""
    if not _safe_clause(text) or _SENSITIVE_RE.search(text):
        return None
    operation = ChangeOperation.ASSERT
    rows = _preference_candidates(text, operation) + _fact_candidates(text, [], utc_now(), operation)
    return rows[0] if len(rows) == 1 else None


def extract_candidates(request: ExtractionRequest) -> list[MemoryCandidate]:
    """从一条用户消息提取 0..N 个候选；不确定时返回空列表。"""
    if request.role != "user" or not request.text.strip():
        return []
    now = request.now
    cleaned = _QUOTE_RE.sub("，", request.text)
    # 玩笑与敏感语境采用整消息保守策略，避免前半句被拆出后误存。
    if _JOKE_RE.search(cleaned) or _SENSITIVE_RE.search(cleaned):
        return []
    operation = ChangeOperation.CORRECT if _CORRECTION_RE.search(cleaned) else ChangeOperation.ASSERT

    # “刚才说错了，是周五”必须只向用户历史回溯，绝不能借用助手补写主题。
    if operation == ChangeOperation.CORRECT and _parse_temporal(cleaned, now):
        topic = _event_topic(cleaned)
        if not topic:
            for turn in reversed(request.history):
                if turn.role != "user":
                    continue
                prior = _QUOTE_RE.sub("，", turn.content)
                if _safe_clause(prior) and _is_self_event(prior):
                    topic = _event_topic(prior)
                    if topic:
                        break
        if topic:
            return _scheduled_event_candidates(topic, cleaned, now, operation)

    found: list[MemoryCandidate] = []
    for raw_clause in _CLAUSE_SPLIT_RE.split(cleaned):
        clause = raw_clause.strip()
        if not _safe_clause(clause):
            continue
        found.extend(_preference_candidates(clause, operation))
        found.extend(_fact_candidates(clause, request.history, now, operation))
        found.extend(_event_candidates(clause, now, operation))
        if re.search(r"^我(?:已经|刚|现在)?离职了", clause):
            found.append(_candidate(
                MemoryType.EVENT, "event:工作变动", "lifecycle", "resigned",
                "用户明确说明：自己已经离职", _excerpt(clause),
                importance=0.8, operation=ChangeOperation.CORRECT,
                occurred_at=now, valid_until=now + timedelta(days=90),
            ))

    unique: list[MemoryCandidate] = []
    seen = set()
    for item in found:
        key = (
            item.memory_type, item.subject, item.predicate, item.value,
            item.operation, item.persist,
        )
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def build_session_summary_candidate(request: SessionSummaryRequest) -> MemoryCandidate | None:
    """构造可替换的会话摘要候选；只读 user 消息，助手文本一律排除。"""
    latest_by_slot: dict[tuple, MemoryCandidate] = {}
    for turn in request.messages:
        if turn.role != "user" or not turn.content.strip():
            continue
        extraction = ExtractionRequest(
            scope=request.scope,
            source=request.source,
            text=turn.content,
            role="user",
            history=[],
            now=request.now,
        )
        for item in extract_candidates(extraction):
            if not item.persist:
                continue
            key = (item.memory_type, item.subject, item.predicate)
            if item.memory_type in (MemoryType.PREFERENCE, MemoryType.RELATIONSHIP):
                key = (*key, item.value)
            latest_by_slot[key] = item

    parts = [item.summary for item in latest_by_slot.values()]
    unresolved = [re.sub(r"\s+", " ", topic).strip()[:60]
                  for topic in request.unresolved_topics if topic.strip()]
    if unresolved:
        parts.append("尚未解决的话题：" + "、".join(unresolved))
    if not parts:
        return None
    value = "；".join(parts)[:480]
    return _candidate(
        MemoryType.SESSION_SUMMARY,
        f"session:{request.source.source_session_id}",
        "context",
        value,
        f"会话摘要（仅来自用户明确陈述）：{value}"[:500],
        "",
        confidence=0.85,
        importance=0.55,
        valid_until=request.now + timedelta(days=30),
    )
