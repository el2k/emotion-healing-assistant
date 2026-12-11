# -*- coding: utf-8 -*-
"""基于词典+规则的本地情绪识别引擎（零外部依赖，可离线运行）。

识别步骤：
  1. 词典命中 + 最长匹配去重（「想哭」里的「哭」、「压力大」里的「压力」不重复计分）
  2. 排除搭配过滤（「麻烦」的「烦」、「积累」的「累」不算情绪）
  3. 否定检测（「不太累」「没有那么难过」「并不怎么开心」都算被否定）
  4. 强度放大（紧贴的程度副词，最多叠加两层）→ 主导情绪 + 强度 + 安抚需求
"""
from .lexicon import (
    ELLIPSIS,
    EMOTION_WORDS,
    EXCLAMATION,
    EXCLUDES,
    HIGH_RISK_WORDS,
    INTENSIFIERS,
    NEGATIONS,
    NEGATION_BLOCKERS,
    NEGATION_FILLERS,
    NEUTRAL,
    NEUTRAL_TYPE,
    NEGATIVE,
    POLARITY_BY_TYPE,
    POSITIVE_TYPES,
)

_FILLERS = sorted(NEGATION_FILLERS, key=len, reverse=True)
_NEGATIONS = sorted(NEGATIONS, key=len, reverse=True)
_INTENSIFIERS = sorted(INTENSIFIERS.items(), key=lambda kv: -len(kv[0]))
_WINDOW = 10                 # 否定词/程度词最多往前看多少个字符
_MAX_BOOST_LAYERS = 2        # 「真的很累」叠加两层，「特别特别特别累」不再继续放大


def is_excluded(text: str, idx: int, word: str) -> bool:
    """词典词在 text[idx] 处是否属于排除搭配，或只是英文单词的一部分。"""
    for compound in EXCLUDES.get(word, ()):
        off = compound.find(word)
        if off >= 0 and text.startswith(compound, idx - off):
            return True
    if word.isascii():
        before = text[idx - 1] if idx > 0 else ""
        after_idx = idx + len(word)
        after = text[after_idx] if after_idx < len(text) else ""
        if (before.isascii() and before.isalpha()) or (after.isascii() and after.isalpha()):
            return True
    return False


def find_keyword(text: str, keyword: str, start: int = 0) -> int:
    """与情绪引擎一致的子串查找：跳过排除搭配。找不到返回 -1。"""
    low = text.lower() if keyword.isascii() else text
    if len(low) != len(text):          # 个别 Unicode 字符小写后长度会变，放弃大小写折叠
        low = text
    idx = low.find(keyword, start)
    while idx >= 0:
        if not is_excluded(text, idx, keyword):
            return idx
        idx = low.find(keyword, idx + 1)
    return -1


def _iter_matches(text: str):
    """全部有效的词典命中：[(起点, 词, 类别, 权重)]，已做最长匹配去重。"""
    found = []
    for cat, words in EMOTION_WORDS.items():
        for word, weight in words.items():
            start = 0
            while True:
                idx = find_keyword(text, word, start)
                if idx < 0:
                    break
                found.append((idx, idx + len(word), word, cat, weight))
                start = idx + len(word)
    # 起点靠前者优先；同一起点长词优先。被**更长**的命中完全覆盖的短词丢弃
    # （跨度完全相同的词属于两个类别——如「不安」同属焦虑与恐惧——要各自保留）。
    found.sort(key=lambda m: (m[0], m[1] - m[0]), reverse=True)
    found.sort(key=lambda m: m[0])
    spans, kept = [], []
    for start, end, word, cat, weight in found:
        if any(s <= start and end <= e and (s, e) != (start, end) for s, e in spans):
            continue
        spans.append((start, end))
        kept.append((start, word, cat, weight))
    return kept


def _has_negation(text: str, idx: int) -> bool:
    """情感词前面是否（隔着程度副词/连接词）紧挨着否定词。"""
    ctx = text[max(0, idx - _WINDOW):idx]
    pos = len(ctx)
    stripped = True
    while stripped and pos > 0:
        stripped = False
        for filler in _FILLERS:
            if pos >= len(filler) and ctx.endswith(filler, 0, pos):
                pos -= len(filler)
                stripped = True
                break
    prefix = ctx[:pos]
    if any(prefix.endswith(blocker) for blocker in NEGATION_BLOCKERS):
        return False
    return any(prefix.endswith(neg) for neg in _NEGATIONS)


def _boost(text: str, idx: int) -> float:
    """取情感词前面紧贴的程度副词，放大情感强度。"""
    ctx = text[max(0, idx - _WINDOW):idx]
    pos, mult, layers = len(ctx), 1.0, 0
    while layers < _MAX_BOOST_LAYERS:
        for word, factor in _INTENSIFIERS:
            if pos >= len(word) and ctx.endswith(word, 0, pos):
                mult *= factor
                pos -= len(word)
                layers += 1
                break
        else:
            break
    return mult


def analyze(text: str) -> dict:
    """输入一条用户消息，返回完整情绪画像。"""
    text = (text or "").strip()
    if not text:
        return _neutral_result()

    scores = {cat: 0.0 for cat in EMOTION_WORDS}      # 带符号：负数表示被否定
    evidence = {cat: 0.0 for cat in EMOTION_WORDS}   # 未被否定的证据强度
    hits = []
    denied_positive = False   # 出现"不/没 + 正向词"（如"不开心"）

    for start, word, cat, weight in _iter_matches(text):
        value = weight * _boost(text, start)
        negated = _has_negation(text, start)
        if negated:
            if cat in POSITIVE_TYPES:
                denied_positive = True
            evidence[cat] -= value
        else:
            evidence[cat] += value
        hits.append({"word": word, "category": cat,
                     "score": round(-value if negated else value, 2)})

    has_ellipsis = any(sym in text for sym in ELLIPSIS)
    has_exclaim = any(sym in text for sym in EXCLAMATION)
    high_risk = [w for w in HIGH_RISK_WORDS if w in text]

    # 主导情绪：先看未被否定的证据；证据不足但出现"不开心"这类被否定的正向词 → 低落
    top = max(evidence, key=lambda k: evidence[k])
    negated_positive_strength = max(
        (-v for cat, v in evidence.items() if cat in POSITIVE_TYPES), default=0.0)
    from_negated_positive = False
    if high_risk:
        dominant, polarity = "低落", NEGATIVE
    elif evidence[top] >= 1.0:
        dominant, polarity = top, POLARITY_BY_TYPE[top]
    elif denied_positive:
        dominant, polarity = "低落", NEGATIVE
        from_negated_positive = True
    else:
        dominant, polarity = NEUTRAL_TYPE, NEUTRAL

    # 强度 0~1（用未被否定的峰值）
    if polarity == NEGATIVE and high_risk:
        raw = 1.0
    else:
        peak = max(evidence.values())
        if from_negated_positive:
            peak = negated_positive_strength      # "我很不开心"：强度取被否定的那个词
        raw = min(1.0, peak / 3.0)
        if polarity == NEGATIVE and has_ellipsis:
            raw = min(1.0, raw * 1.15)
        if polarity != NEUTRAL and has_exclaim:
            raw = min(1.0, raw * 1.1)

    # 负向安抚强度
    heal_score = 0.0
    if polarity == NEGATIVE:
        heal_score = 1.0 if high_risk else min(1.0, raw * 0.6 + 0.25)

    return {
        "emotion_type": dominant,
        "polarity": polarity,
        "score": round(raw, 3),
        "heal_score": round(heal_score, 3),
        "high_risk": high_risk,
        "hits": hits[:20],
        "source": "rule",
    }


def _neutral_result() -> dict:
    return {
        "emotion_type": NEUTRAL_TYPE,
        "polarity": NEUTRAL,
        "score": 0.0,
        "heal_score": 0.0,
        "high_risk": [],
        "hits": [],
        "source": "rule",
    }
