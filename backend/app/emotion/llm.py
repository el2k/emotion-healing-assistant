# -*- coding: utf-8 -*-
"""大模型情绪深度分析（可选）。未配置/断路器打开/调用失败时返回 None，自动降级。"""
import json

from ..services import llm_client
from ..config import settings

_SYSTEM_PROMPT = (
    "你是一个温柔的中文情绪分析师。分析用户说的话，只输出 JSON，不要任何解释。"
    "JSON 结构：{\"emotion_type\":\"情绪类别\",\"polarity\":\"positive|negative|neutral\","
    "\"score\":0到1的强度,\"heal_score\":0到1的安抚需要度,\"high_risk\":bool,"
    "\"needs_care\":bool,\"suggestion\":\"简短疗愈建议\","
    "\"dialogue_act\":\"listen|repair|close|celebrate|chat|help|unknown\"}。"
    "dialogue_act 指说话目的。倾诉或苦笑用 listen，指出你误解了用 repair，"
    "明确告别用 close，分享喜讯用 celebrate，平常聊天用 chat，"
    "本人主动请求解决具体问题用 help，不确定用 unknown。不要把引述当请求。"
    "情绪类别从以下选：喜悦、平静、感恩、期待、悲伤、焦虑、愤怒、恐惧、孤独、委屈、低落、中性。"
    "若用户出现轻生/自伤/绝望倾向，high_risk 必须为 true。"
)


_SEMANTIC = (
    '补充同一 JSON 内的 semantic 字段，结构为 {"subject":{"kind":"self|other|mixed|quoted|fictional|unknown"},'
    '"rhetorical_flags":[]}。kind 只选一种，表示事件经历者，反讽填 ["sarcasm"]，苦笑填 ["forced_positive"]，'
    '没有明确证据则留空。不输出解释。'
)


def _parse(text: str) -> dict | None:
    """从模型回复中容错提取 JSON。"""
    if not text:
        return None
    cleaned = text.strip()
    # 去掉可能的 markdown 代码围栏
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end < start:
            return None
        try:
            data = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict) or "emotion_type" not in data:
        return None
    return data


async def analyze(user_message: str, model: str | None = None) -> dict | None:
    """调用大模型深度分析；失败/未配置返回 None。model 为空用全局默认。"""
    if not llm_client.configured():
        return None
    content, usage = await llm_client.chat(
        [{"role": "system", "content": _SYSTEM_PROMPT + (_SEMANTIC if settings.DIALOGUE_ENGINE_V3 else "")},
         {"role": "user", "content": user_message}],
        scene="analyze", model=model, temperature=0.2)
    if content is None:
        return None
    data = _parse(content)
    if not data:
        return None

    risk = data.get("high_risk")
    return {
        "emotion_type": data["emotion_type"],
        "semantic": data.get("semantic"),
        "dialogue_act": data.get("dialogue_act"),
        "score": data.get("score", data.get("confidence")),
        "heal_score": data.get("heal_score"),
        "high_risk": ["模型识别到高风险"] if risk is True or
                     (isinstance(risk, str) and risk.strip().lower() == "true") else [],
        "suggestion": data.get("suggestion"),
        "source": "llm",
        # 供上层记录 token 用量（管理后台按模型统计「花费」）
        "model": model or llm_client.settings.LLM_MODEL,
        "usage": usage,
    }
