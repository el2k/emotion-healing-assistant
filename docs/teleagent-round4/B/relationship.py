# -*- coding: utf-8 -*-
"""关系状态与边界 · 纯函数状态机（任务 B / 第四轮）。

设计目标
--------
把「角色与用户此刻的相处距离」收敛成一个有限、可解释、可回退的状态机，
替换 dialogue_engine.enrich 里凭轮数/正则临时拼出来的 stage 判定。

硬边界（务必遵守）
------------------
1. 纯函数：无数据库、无网络、无文件、无全局可变状态。所有常量不可变，
   每次调用只依赖入参，返回全新 dict，绝不改写入参。
2. 不给人打亲密分：状态只有离散枚举 stage / distance，没有 0~100 的分数，
   也没有任何「累计够 N 轮就升级」的计数驱动。
3. 保持距离优先：一旦 distance=reserved，普通问候、换话题、助手自称熟悉、
   礼貌客套都不能解除；只有用户本人显式撤回（revoke_distance）才解除。
4. 不升级于弱证据：三轮聊天、负面情绪、付费、持续上线、脆弱经历都不是输入，
   也永远不能触发升级。升级只认本人显式、已核实的结构化信号。
5. 不发放权限：本模块只产出 stage/distance/reason_code/changed，绝不产出
   allow_question / allow_advice / 工具 / 写记忆等权限。权限仍由 dialog_policy 决定。
6. 不替代危机逻辑：crisis=True 时原样冻结上一状态，关系判定让位给安全处置。
7. 隔离：状态按 (user_id, persona_id, session_id) 三元组隔离。本模块自身无状态，
   隔离由调用方负责——只把「同一用户、同一角色、同一会话」的上一状态传进来。
   当前仅会话内持久；跨会话沿用必须先取得用户显式许可，本模块不实现跨会话。

输入契约
--------
transition(previous, signals) -> dict

previous：上一轮「已提交」的关系状态 dict，或 None（首轮）。
    合法字段见 STATE_FIELDS；非法/缺失按保守默认重置，不抛异常。

signals：本轮「已核实」的结构化信号 dict。只接受下表中的有界键，未知键忽略。
    所有关系信号都是布尔，且仅当值严格为 True 才生效（"yes"/1/非空串一律忽略）。
    关系信号只有在 source=="self"（用户本人、已核实非引述非反讽）时才被采纳。

    控制信号：
      committed  bool  默认 True。本轮是否已提交。False（未提交/中断）→ 冻结。
                       缺省视为 True；若给了非布尔值，失败关闭，按 False 处理。
      crisis     bool  默认 False。危机旁路。True → 冻结，让位安全处置。
      source     str   默认 "self"。枚举 self/quoted/reported/assistant/unknown。
                       非 self → 忽略全部关系信号（引述、转述、助手自称均无效）。

    关系信号（仅 source=="self" 且 committed 且非 crisis 时生效）：
      keep_distance     本人明确要求保持距离（「别套近乎」「保持距离」「别太亲近」）。
      distrust          本人明确不信任（「我不信任你」）。比 keep_distance 更强的降级。
      trust             本人明确信任（「我信任你」「我愿意相信你」）。
      familiar          本人明确熟悉/自在（「跟你聊挺放松」「我们算熟了」）。
      revoke_distance   本人明确撤回距离要求（「不用保持距离了」「可以亲近些」）。
      revoke_trust      本人明确撤回信任（「我收回刚才说信任你的话」）。
      politeness        礼貌客套（「不用客气」）。仅礼貌层，不升级、不解除距离。
      repair            本人纠正/澄清先前被误读的表达（「我不是那个意思」）。

    明确「不是信号」、传了也被忽略的量：user_turns / emotion / payment /
    online_duration / vulnerability / greeting / topic_switch / assistant_familiarity。
    助手自称熟悉请走 source="assistant"，同样无效。

输出
----
全新 dict，至少含：
    stage        first_meeting / familiar / trust / user_distance
    distance     normal / reserved
    reason_code  有界枚举，解释本次转换（见 REASON_CODES）
    changed      bool，stage 或 distance 相对 previous 是否变化（幂等重复事件为 False）
    version      状态结构版本（=1）
    resume_stage 内部书签：被施加距离前的 stage，仅供显式撤回时恢复，非亲密分。

证据缺失时保持未知
------------------
- previous=None 且无任何本人信号 → first_meeting / normal / reason=initial。
- 有 previous 但本轮无有效本人信号 → 原样保持，reason=no_signal_keep。
- 信号来自引述/转述/助手/未知主体 → 原样保持，reason=non_self_source_ignored。
- 未提交/中断/危机 → 原样保持，reason 分别为 turn_not_committed / crisis_bypass。
绝不因为「聊了很久」「情绪很糟」「付了费」就臆测关系更近。
"""
from __future__ import annotations

from typing import Any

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
    if stage not in STAGES or distance not in DISTANCES:
        return _base_state(), "invalid"
    resume = previous.get("resume_stage")
    if resume not in STAGES:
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
    out["source"] = source if source in SOURCES else "unknown"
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
        return _result(prev, "user_distance", "reserved", new_resume, "distance_set")

    # ---- 2. 显式撤回距离（解除 reserved，恢复书签） ----
    if sig["revoke_distance"]:
        if distance == "reserved":
            return _result(prev, resume, "normal", "first_meeting", "distance_revoked")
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