"""Session-scoped relationship transitions, adapted from TeleAgent round 4 B."""
from __future__ import annotations

import re
from typing import Any

from .semantic_understanding.rules import mask_quotes

VERSION = 1

# ---- 有界枚举（不可变） ----------------------------------------------------
STAGES = frozenset({"first_meeting", "familiar", "trust", "user_distance"})
DISTANCES = frozenset({"normal", "reserved"})
SOURCES = frozenset({"self", "quoted", "reported", "assistant", "unknown"})

REASON_CODES = frozenset({
    "initial",                    # 首轮、无信号
    "invalid_previous_reset",     # 上一状态非法，保守重置
    "turn_not_committed",         # 未提交/中断，冻结
    "crisis_bypass",              # 危机旁路，冻结
    "non_self_source_ignored",    # 引述/转述/助手/未知主体，忽略
    "distance_set",               # 本人要求保持距离
    "distrust_set",               # 本人明确不信任（更强降级）
    "distance_revoked",           # 本人显式撤回距离，恢复书签 stage
    "trust_set",                  # 本人显式信任
    "trust_revoked",              # 本人显式撤回信任，降级
    "familiar_set",               # 本人显式熟悉
    "repair_revert",              # 误会修复，回退一级
    "repair_no_effect",           # 修复但无可回退
    "politeness_no_effect",       # 不用客气，仅礼貌，不动关系
    "distance_priority",          # 已 reserved，信任/熟悉被距离优先挡下
    "no_downgrade",               # 已 trust，熟悉信号不使其降级
    "nothing_to_revoke",          # 撤回但当前无可撤回
    "no_signal_keep",             # 无有效信号，保持
})

# 关系信号键（布尔，严格 is True 才生效）
_RELATIONAL_KEYS = (
    "keep_distance", "distrust", "trust", "familiar",
    "revoke_distance", "revoke_trust", "politeness", "repair",
)
STATE_FIELDS = ("version", "stage", "distance", "resume_stage")


def _base_state() -> dict:
    """保守默认：初次见面、正常距离。"""
    return {"version": VERSION, "stage": "first_meeting",
            "distance": "normal", "resume_stage": "first_meeting"}


def initial_state() -> dict:
    """供调用方初始化首轮状态（与 transition(None, {}) 的 stage/distance 一致）。"""
    return _base_state()


def _sanitize_previous(previous: Any) -> tuple[dict, str]:
    """返回 (规范化的上一状态, 来源标记 none/ok/invalid)。非法一律保守重置。"""
    if previous is None:
        return _base_state(), "none"
    if not isinstance(previous, dict):
        return _base_state(), "invalid"
    stage = previous.get("stage")
    distance = previous.get("distance")
    if (not isinstance(stage, str) or stage not in STAGES
            or not isinstance(distance, str) or distance not in DISTANCES
            or (stage == "user_distance") != (distance == "reserved")):
        if distance == "reserved" or stage == "user_distance":
            return {**_base_state(), "stage": "user_distance", "distance": "reserved"}, "invalid"
        return _base_state(), "invalid"
    resume = previous.get("resume_stage")
    if not isinstance(resume, str) or resume not in STAGES or resume == "user_distance":
        resume = "first_meeting"
    return {"version": VERSION, "stage": stage,
            "distance": distance, "resume_stage": resume}, "ok"


def _sanitize_signals(signals: Any) -> dict:
    """只提取有界键；关系信号严格 is True；非法类型失败关闭。"""
    if not isinstance(signals, dict):
        signals = {}
    out: dict = {}
    committed = signals.get("committed", True)
    out["committed"] = committed if isinstance(committed, bool) else False
    crisis = signals.get("crisis", False)
    out["crisis"] = crisis if isinstance(crisis, bool) else False
    source = signals.get("source", "self")
    out["source"] = source if isinstance(source, str) and source in SOURCES else "unknown"
    for key in _RELATIONAL_KEYS:
        out[key] = signals.get(key) is True
    return out


def _result(prev: dict, stage: str, distance: str, resume: str, reason: str) -> dict:
    """组装全新输出；changed 只看 stage/distance，书签变化不算关系变化。"""
    changed = (stage != prev["stage"]) or (distance != prev["distance"])
    return {"version": VERSION, "stage": stage, "distance": distance,
            "resume_stage": resume, "reason_code": reason, "changed": changed}


def transition(previous: Any, signals: Any) -> dict:
    """唯一入口。纯函数：依赖入参、返回全新 dict、不改写入参、无副作用。

    决策顺序（保持距离优先、降级优先于升级、显式撤回/修复优先于新升级）：
      控制闸：未提交 → 危机 → 非本人主体
      关系：施加距离/不信任 → 撤回距离 → 撤回信任 → 误会修复
            → 信任升级 → 熟悉升级 → 礼貌（无效）→ 无信号保持
    矛盾信号：距离优先于信任；不信任优先于保持距离；撤回距离优先于新升级。
    """
    prev, kind = _sanitize_previous(previous)
    sig = _sanitize_signals(signals)
    stage, distance, resume = prev["stage"], prev["distance"], prev["resume_stage"]

    # ---- 控制闸：这些情况一律冻结上一状态 ----
    if not sig["committed"]:
        return _result(prev, stage, distance, resume, "turn_not_committed")
    if sig["crisis"]:
        return _result(prev, stage, distance, resume, "crisis_bypass")
    if sig["source"] != "self":
        return _result(prev, stage, distance, resume, "non_self_source_ignored")

    # ---- 1. 施加距离 / 不信任（降级，最高优先） ----
    if sig["keep_distance"] or sig["distrust"]:
        if sig["distrust"]:
            # 不信任是更强降级：恢复书签保守归零，撤回后不自动回到 trust。
            return _result(prev, "user_distance", "reserved", "first_meeting", "distrust_set")
        # 礼貌性保持距离：记录被施加前的 stage，供显式撤回时恢复。
        new_resume = stage if stage != "user_distance" else resume
        if sig["revoke_trust"]:
            new_resume = "first_meeting"
        return _result(prev, "user_distance", "reserved", new_resume, "distance_set")

    # ---- 2. 显式撤回距离（解除 reserved，恢复书签） ----
    if sig["revoke_trust"] and resume == "trust":
        resume = "first_meeting"
        if not sig["revoke_distance"]:
            return _result(prev, stage, distance, resume, "trust_revoked")
    if sig["revoke_distance"]:
        if distance == "reserved":
            return _result(prev, resume, "normal", "first_meeting", "distance_revoked")
        if not (sig["familiar"] or sig["revoke_trust"]):
            return _result(prev, stage, distance, resume, "nothing_to_revoke")

    # ---- 3. 显式撤回信任（从 trust 降一级） ----
    if sig["revoke_trust"]:
        if stage == "trust":
            return _result(prev, "familiar", distance, resume, "trust_revoked")
        return _result(prev, stage, distance, resume, "nothing_to_revoke")

    # ---- 4. 误会修复（回退一级；不解除 reserved） ----
    if sig["repair"]:
        if stage == "trust":
            return _result(prev, "familiar", distance, resume, "repair_revert")
        if stage == "familiar":
            return _result(prev, "first_meeting", distance, resume, "repair_revert")
        return _result(prev, stage, distance, resume, "repair_no_effect")

    # ---- 5. 信任升级（距离优先挡下） ----
    if sig["trust"]:
        if distance == "reserved":
            return _result(prev, stage, distance, resume, "distance_priority")
        return _result(prev, "trust", "normal", resume, "trust_set")

    # ---- 6. 熟悉升级（距离优先；不使 trust 降级） ----
    if sig["familiar"]:
        if distance == "reserved":
            return _result(prev, stage, distance, resume, "distance_priority")
        if stage == "trust":
            return _result(prev, stage, distance, resume, "no_downgrade")
        return _result(prev, "familiar", "normal", resume, "familiar_set")

    # ---- 7. 礼貌客套：不升级、不解除距离 ----
    if sig["politeness"]:
        return _result(prev, stage, distance, resume, "politeness_no_effect")

    # ---- 8. 无有效信号：保持（证据缺失即未知） ----
    if kind == "none":
        reason = "initial"
    elif kind == "invalid":
        reason = "invalid_previous_reset"
    else:
        reason = "no_signal_keep"
    return _result(prev, stage, distance, resume, reason)

# Only explicit, standalone phrases qualify. No relationship evidence from the
# assistant, the number of turns, distress, or a model's guess at sentiment.
_CUES = (
    ("keep_distance", r"别套近乎|别(?:跟我)?太亲近|不要这么亲|(?:我们)?保持(?:一点|点|些|一定的)?距离吧?|(?:别|不要)(?:再)?叫我.{1,12}"),
    ("distrust", r"我(?:已经|现在)?(?:不再|不太|不)(?:信任|相信)你了?"),
    ("revoke_trust", r"我收回(?:刚才|之前)?(?:说)?信任你(?:的话|那句话)?"),
    ("trust", r"我(?:真的|很|愿意)?(?:信任|相信)你"),
    ("familiar", r"(?:我)?跟你聊(?:天)?挺放松的?|我们(?:已经|算)?熟了|(?:可以)?像朋友一样聊(?:天)?吧?"),
    ("revoke_distance", r"(?:不必|不用|不需要)(?:再)?保持(?:一点|点)?距离了?|可以亲(?:切|近)(?:一点|些)|可以像朋友一样聊(?:天)?吧?"),
    ("politeness", r"不用(?:那么|这么)?客气"),
    ("repair", r"(?:你误会了|我不是那个意思).{0,5}(?:我们的关系|我们有多熟|信任你)"),
)


def observe(previous, text, frame):
    before = previous.get("relationship")
    if not before and previous.get("distance") == "reserved":
        before = {"stage": "user_distance", "distance": "reserved"}
    own, quotes = mask_quotes(text)
    sig = {"source": "self"}
    uncertain = (any(f.value in ("sarcasm", "forced_positive", "masking") for f in frame.rhetorical_flags)
                 or frame.subject.kind.value == "fictional")
    reported = False
    for clause in re.split(r"([，,。；;！!\n])", own):
        if re.fullmatch(r"[。；;！!\n]", clause):
            reported = False
        if re.search(r"(?:他|她|朋友|同事|对方|别人).{0,6}(?:说|写|表示|问|告诉我)|假如|假设|如果|要是|在梦里|你刚才说", clause):
            reported = True
        if reported:
            continue
        clause = re.sub(r"^(?:请你|请|也|但|不过|还是|咱们|你先|先)", "", clause.strip())
        for key, pattern in _CUES:
            if re.fullmatch(pattern, clause) and (not uncertain or key in ("keep_distance", "distrust", "revoke_trust")):
                sig[key] = True
    if len(sig) == 1 and (quotes or uncertain or reported):
        sig["source"] = "unknown"
    return transition(before, sig)
