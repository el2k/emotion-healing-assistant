# -*- coding: utf-8 -*-
"""意图识别：判断用户这句是在倾诉、求助、分享、闲聊还是危机求助。

关键词规则实现，轻量、离线可用。危机词表复用情绪引擎的 HIGH_RISK_WORDS（单一来源），
不会出现「意图层认得、情绪层不认得」的漏洞。
"""

from .lexicon import HIGH_RISK_WORDS

# 意图 -> 关键词（按优先级列出；同句命中多个意图时取优先级最高的）
INTENT_KEYWORDS = {
    "求助": ["怎么办", "帮我", "我该", "如何", "怎么才能", "有没有办法",
             "建议", "教我", "求助", "能不能帮"],
    "分享": ["告诉你", "跟你分享", "跟你讲", "说给你听", "太好了", "居然", "哈哈", "嘻嘻"],
    "倾诉": ["难过", "累", "委屈", "孤独", "压力", "烦", "好难受", "撑不住",
             "想哭", "睡不着", "焦虑", "害怕", "好累", "不开心", "低落", "emo"],
    "闲聊": ["你好", "在吗", "你是谁", "随便聊聊", "在不在"],
}

# 检测顺序：危机 > 求助 > 倾诉 > 分享 > 闲聊（分享排在倾诉后：分享里带情绪词的按倾诉处理）
_PRIORITY = ["求助", "倾诉", "分享", "闲聊"]
_DEFAULT_INTENT = "倾诉"


def detect(text: str, high_risk: bool = False) -> str:
    """返回意图标签。危机（高风险词命中）最优先，默认按倾诉处理（治愈场景兜底）。"""
    if high_risk or any(w in (text or "") for w in HIGH_RISK_WORDS):
        return "危机"
    text = text or ""
    for intent in _PRIORITY:
        for kw in INTENT_KEYWORDS[intent]:
            if kw in text:
                return intent
    return _DEFAULT_INTENT


def explain(text: str, high_risk: bool = False) -> dict:
    """意图判定过程解释（供 Agent 链路追踪展示，不影响 detect 主逻辑）。"""
    text = text or ""
    if high_risk:
        hits = [{"keyword": "(情绪引擎高风险)", "intent": "危机"}]
    else:
        risk_hits = [w for w in HIGH_RISK_WORDS if w in text]
        if risk_hits:
            return {"intent": "危机", "path": f"高风险词「{risk_hits[0]}」→ 危机",
                    "hits": [{"keyword": w, "intent": "危机"} for w in risk_hits[:8]]}
        hits = [{"keyword": kw, "intent": label}
                for label in _PRIORITY for kw in INTENT_KEYWORDS[label]
                if kw in text]
    if hits:
        top = hits[0]
        return {"intent": top["intent"],
                "path": f"关键词命中「{top['keyword']}」→ {top['intent']}",
                "hits": hits[:8]}
    return {"intent": _DEFAULT_INTENT, "path": "无关键词命中 → 默认倾诉（治愈场景兜底）",
            "hits": []}
