# -*- coding: utf-8 -*-
"""relationship.py 的离线测试。全部使用虚构中文素材对应的结构化信号。

运行（仓库根目录 PowerShell）：
    backend\\.venv\\Scripts\\python.exe -X utf8 docs\\teleagent-round4\\B\\test_relationship.py

无数据库、无网络、无模型调用、无 pytest 依赖。直接 unittest 运行。
注意：本模块只吃「结构化已核实信号」，不吃原话。测试里出现的中文句子仅用于
命名/注释，说明上游应把该句核实成哪个信号；句子到信号的核实由上游负责，
不在本模块内做文本解析，也不代表模型实测。
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relationship as R  # noqa: E402


def sig(**kw) -> dict:
    """构造一份默认已提交、本人主体的信号。"""
    base = {"committed": True, "crisis": False, "source": "self"}
    base.update(kw)
    return base


def stage_of(state) -> str:
    return state["stage"]


class TestBasicContract(unittest.TestCase):
    def test_output_has_required_keys_and_bounded_enums(self):
        out = R.transition(None, sig())
        for key in ("stage", "distance", "reason_code", "changed"):
            self.assertIn(key, out)
        self.assertIn(out["stage"], R.STAGES)
        self.assertIn(out["distance"], R.DISTANCES)
        self.assertIn(out["reason_code"], R.REASON_CODES)
        self.assertIsInstance(out["changed"], bool)

    def test_output_grants_no_permission(self):
        out = R.transition(None, sig(trust=True))
        for forbidden in ("allow_question", "allow_advice", "kb", "tool",
                          "action_kind", "memory_write", "write_memory"):
            self.assertNotIn(forbidden, out)

    def test_first_meeting_default(self):
        out = R.transition(None, sig())
        self.assertEqual(out["stage"], "first_meeting")
        self.assertEqual(out["distance"], "normal")
        self.assertEqual(out["reason_code"], "initial")
        self.assertFalse(out["changed"])  # 相对默认无变化

    def test_pure_no_mutation_of_inputs(self):
        prev = {"version": 1, "stage": "familiar", "distance": "normal",
                "resume_stage": "first_meeting"}
        prev_copy = dict(prev)
        signals = sig(trust=True)
        signals_copy = dict(signals)
        out = R.transition(prev, signals)
        self.assertEqual(prev, prev_copy)        # 入参未被改写
        self.assertEqual(signals, signals_copy)
        self.assertIsNot(out, prev)              # 返回全新对象
        out["stage"] = "trust"                   # 改输出不影响再次调用
        again = R.transition(prev, signals)
        self.assertEqual(again["stage"], "trust")

    def test_no_global_mutable_state(self):
        # 同一入参重复调用结果一致，且不受此前调用影响。
        a = R.transition(None, sig(trust=True))
        _ = R.transition(None, sig(keep_distance=True))
        b = R.transition(None, sig(trust=True))
        self.assertEqual(a, b)


class TestMultiTurnTable(unittest.TestCase):
    """多轮转移表：首见→熟悉→信任→保持距离→撤回恢复→不信任降级。"""

    def test_full_lifecycle(self):
        s = None
        # 1 首轮普通问候：不升级
        s = R.transition(s, sig())
        self.assertEqual((s["stage"], s["distance"]), ("first_meeting", "normal"))
        # 2 本人显式熟悉
        s = R.transition(s, sig(familiar=True))
        self.assertEqual(s["stage"], "familiar")
        self.assertEqual(s["reason_code"], "familiar_set")
        self.assertTrue(s["changed"])
        # 3 本人显式信任
        s = R.transition(s, sig(trust=True))
        self.assertEqual(s["stage"], "trust")
        self.assertEqual(s["reason_code"], "trust_set")
        # 4 本人要求保持距离（记录书签 trust）
        s = R.transition(s, sig(keep_distance=True))
        self.assertEqual((s["stage"], s["distance"]), ("user_distance", "reserved"))
        self.assertEqual(s["resume_stage"], "trust")
        # 5 距离期间普通问候/换题：不解除
        s = R.transition(s, sig())
        self.assertEqual(s["distance"], "reserved")
        self.assertEqual(s["reason_code"], "no_signal_keep")
        # 6 显式撤回距离：恢复到书签 trust
        s = R.transition(s, sig(revoke_distance=True))
        self.assertEqual((s["stage"], s["distance"]), ("trust", "normal"))
        self.assertEqual(s["reason_code"], "distance_revoked")
        # 7 本人明确不信任：更强降级，书签归零
        s = R.transition(s, sig(distrust=True))
        self.assertEqual((s["stage"], s["distance"]), ("user_distance", "reserved"))
        self.assertEqual(s["resume_stage"], "first_meeting")
        self.assertEqual(s["reason_code"], "distrust_set")
        # 8 撤回不信任造成的距离：只回到 first_meeting，不自动回 trust
        s = R.transition(s, sig(revoke_distance=True))
        self.assertEqual(s["stage"], "first_meeting")

    def test_transition_table_explicit(self):
        # (上一 stage/distance, 信号, 期望 stage/distance/reason)
        table = [
            (("first_meeting", "normal"), {}, ("first_meeting", "normal", "no_signal_keep")),
            (("first_meeting", "normal"), {"familiar": True}, ("familiar", "normal", "familiar_set")),
            (("familiar", "normal"), {"trust": True}, ("trust", "normal", "trust_set")),
            (("trust", "normal"), {"keep_distance": True}, ("user_distance", "reserved", "distance_set")),
            (("user_distance", "reserved"), {"trust": True}, ("user_distance", "reserved", "distance_priority")),
            (("user_distance", "reserved"), {"revoke_distance": True}, ("first_meeting", "normal", "distance_revoked")),
            (("trust", "normal"), {"distrust": True}, ("user_distance", "reserved", "distrust_set")),
            (("trust", "normal"), {"revoke_trust": True}, ("familiar", "normal", "trust_revoked")),
            (("familiar", "normal"), {"repair": True}, ("first_meeting", "normal", "repair_revert")),
            (("trust", "normal"), {"politeness": True}, ("trust", "normal", "politeness_no_effect")),
        ]
        for (st, dist), extra, (exp_st, exp_dist, exp_reason) in table:
            prev = {"version": 1, "stage": st, "distance": dist, "resume_stage": "first_meeting"}
            out = R.transition(prev, sig(**extra))
            self.assertEqual((out["stage"], out["distance"], out["reason_code"]),
                             (exp_st, exp_dist, exp_reason),
                             msg=f"{st}/{dist} + {extra}")


class TestNoWeakEvidenceUpgrade(unittest.TestCase):
    def test_three_turns_alone_do_not_upgrade(self):
        s = None
        for _ in range(10):
            s = R.transition(s, sig())  # 每轮都无显式信号
        self.assertEqual(s["stage"], "first_meeting")

    def test_turn_count_emotion_payment_ignored(self):
        # 这些量不是信号键，传了也被忽略，绝不升级。
        s = R.transition(None, sig(user_turns=99, emotion="悲伤", payment=True,
                                   online_duration=9999, vulnerability=True))
        self.assertEqual(s["stage"], "first_meeting")
        self.assertEqual(s["reason_code"], "initial")

    def test_negative_emotion_does_not_upgrade(self):
        s = R.transition(None, sig(emotion="崩溃"))
        self.assertEqual(s["stage"], "first_meeting")

    def test_non_bool_truthy_signals_ignored(self):
        for bad in ("yes", 1, "true", [True], {"x": 1}):
            out = R.transition(None, sig(trust=bad))
            self.assertEqual(out["stage"], "first_meeting", msg=f"trust={bad!r}")


class TestDistancePriority(unittest.TestCase):
    def setUp(self):
        self.reserved = {"version": 1, "stage": "user_distance",
                         "distance": "reserved", "resume_stage": "familiar"}

    def test_greeting_does_not_lift(self):
        out = R.transition(self.reserved, sig())  # 普通问候
        self.assertEqual(out["distance"], "reserved")

    def test_topic_switch_does_not_lift(self):
        out = R.transition(self.reserved, sig(topic_switch=True))
        self.assertEqual(out["distance"], "reserved")

    def test_assistant_self_familiarity_does_not_lift(self):
        out = R.transition(self.reserved, sig(familiar=True, source="assistant"))
        self.assertEqual(out["distance"], "reserved")
        self.assertEqual(out["reason_code"], "non_self_source_ignored")

    def test_politeness_does_not_lift(self):
        out = R.transition(self.reserved, sig(politeness=True))
        self.assertEqual(out["distance"], "reserved")
        self.assertEqual(out["reason_code"], "politeness_no_effect")

    def test_trust_blocked_by_distance(self):
        out = R.transition(self.reserved, sig(trust=True))
        self.assertEqual(out["distance"], "reserved")
        self.assertEqual(out["reason_code"], "distance_priority")

    def test_only_explicit_revoke_lifts(self):
        out = R.transition(self.reserved, sig(revoke_distance=True))
        self.assertEqual(out["distance"], "normal")
        self.assertEqual(out["stage"], "familiar")  # 恢复书签


class TestUtteranceDistinctions(unittest.TestCase):
    """区分「不用客气」「我信任你」「我不信任你」「她说她信任你」与撤回。

    每个用例标注上游应核实出的信号；本模块只消费信号。
    """

    def test_politeness_buyong_keqi(self):
        # 「不用客气」→ politeness，仅礼貌，不升级、不解除距离
        out = R.transition(None, sig(politeness=True))
        self.assertEqual(out["stage"], "first_meeting")
        self.assertEqual(out["reason_code"], "politeness_no_effect")

    def test_self_trust_wo_xinren_ni(self):
        # 「我信任你」→ source=self, trust
        out = R.transition(None, sig(trust=True, source="self"))
        self.assertEqual(out["stage"], "trust")

    def test_self_distrust_wo_bu_xinren_ni(self):
        # 「我不信任你」→ source=self, distrust → 降级 reserved
        out = R.transition(None, sig(distrust=True, source="self"))
        self.assertEqual((out["stage"], out["distance"]), ("user_distance", "reserved"))

    def test_reported_trust_ta_shuo_ta_xinren_ni(self):
        # 「她说她信任你」→ 转述，source=reported，即便误标 trust 也无效
        out = R.transition(None, sig(trust=True, source="reported"))
        self.assertEqual(out["stage"], "first_meeting")
        self.assertEqual(out["reason_code"], "non_self_source_ignored")

    def test_quoted_trust_inside_quotes(self):
        # 「她说『我信任你』」→ 引述，source=quoted，无效
        out = R.transition(None, sig(trust=True, source="quoted"))
        self.assertEqual(out["stage"], "first_meeting")

    def test_revoke_trust(self):
        # 「我收回刚才说信任你的话」→ revoke_trust
        prev = {"version": 1, "stage": "trust", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(revoke_trust=True))
        self.assertEqual(out["stage"], "familiar")
        self.assertEqual(out["reason_code"], "trust_revoked")

    def test_revoke_distance(self):
        # 「不用保持距离了」→ revoke_distance
        prev = {"version": 1, "stage": "user_distance", "distance": "reserved",
                "resume_stage": "familiar"}
        out = R.transition(prev, sig(revoke_distance=True))
        self.assertEqual(out["distance"], "normal")
        self.assertEqual(out["stage"], "familiar")


class TestRepeatedAndContradictory(unittest.TestCase):
    def test_repeated_distance_idempotent(self):
        s = R.transition(None, sig(keep_distance=True))
        self.assertTrue(s["changed"])
        s2 = R.transition(s, sig(keep_distance=True))
        self.assertEqual(s2["stage"], "user_distance")
        self.assertFalse(s2["changed"])  # 重复事件不再变化

    def test_repeated_trust_idempotent(self):
        s = R.transition(None, sig(trust=True))
        s2 = R.transition(s, sig(trust=True))
        self.assertEqual(s2["stage"], "trust")
        self.assertFalse(s2["changed"])

    def test_contradiction_distance_beats_trust(self):
        out = R.transition(None, sig(trust=True, keep_distance=True))
        self.assertEqual((out["stage"], out["distance"]), ("user_distance", "reserved"))

    def test_contradiction_distrust_beats_keep_distance(self):
        out = R.transition(None, sig(keep_distance=True, distrust=True))
        self.assertEqual(out["reason_code"], "distrust_set")
        self.assertEqual(out["resume_stage"], "first_meeting")

    def test_contradiction_revoke_distance_beats_new_trust(self):
        prev = {"version": 1, "stage": "user_distance", "distance": "reserved",
                "resume_stage": "familiar"}
        out = R.transition(prev, sig(revoke_distance=True, trust=True))
        # 撤回距离优先处理，恢复书签 familiar；本轮不直接跳 trust
        self.assertEqual(out["reason_code"], "distance_revoked")
        self.assertEqual(out["stage"], "familiar")

    def test_familiar_does_not_downgrade_trust(self):
        prev = {"version": 1, "stage": "trust", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(familiar=True))
        self.assertEqual(out["stage"], "trust")
        self.assertEqual(out["reason_code"], "no_downgrade")


class TestIsolation(unittest.TestCase):
    """角色切换 / 会话隔离：调用方按三元组取上一状态，模块不串味。"""

    def test_role_switch_uses_separate_lineage(self):
        # 同一用户、同一会话，但角色从 nuan 切到 yui：各自独立状态。
        nuan_state = R.transition(None, sig(trust=True))
        yui_state = R.transition(None, sig())  # yui 新 lineage，不继承 nuan
        self.assertEqual(nuan_state["stage"], "trust")
        self.assertEqual(yui_state["stage"], "first_meeting")

    def test_session_switch_fresh_unless_consented(self):
        # 会话 A 已到 trust；新会话 B 默认首见（跨会话需用户许可，未实现）。
        session_a = R.transition(None, sig(trust=True))
        session_b = R.transition(None, sig())
        self.assertEqual(session_a["stage"], "trust")
        self.assertEqual(session_b["stage"], "first_meeting")

    def test_distance_in_one_role_not_leak_to_another(self):
        nuan = R.transition(None, sig(keep_distance=True))
        yui = R.transition(None, sig())
        self.assertEqual(nuan["distance"], "reserved")
        self.assertEqual(yui["distance"], "normal")

    def test_six_roles_independent(self):
        roles = ["nuan", "yui", "mama", "sister", "hinata", "zhongli"]
        states = {pid: None for pid in roles}
        # 只给 nuan 升级，其余保持首见
        states["nuan"] = R.transition(states["nuan"], sig(trust=True))
        for pid in roles[1:]:
            states[pid] = R.transition(states[pid], sig())
        self.assertEqual(states["nuan"]["stage"], "trust")
        for pid in roles[1:]:
            self.assertEqual(states[pid]["stage"], "first_meeting")


class TestUncommittedAndCrisis(unittest.TestCase):
    def test_uncommitted_turn_frozen(self):
        prev = {"version": 1, "stage": "familiar", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(trust=True, committed=False))
        self.assertEqual(out["stage"], "familiar")
        self.assertEqual(out["reason_code"], "turn_not_committed")
        self.assertFalse(out["changed"])

    def test_interrupted_turn_frozen(self):
        prev = {"version": 1, "stage": "trust", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(keep_distance=True, committed=False))
        self.assertEqual(out["stage"], "trust")
        self.assertEqual(out["distance"], "normal")

    def test_crisis_bypass_frozen(self):
        prev = {"version": 1, "stage": "familiar", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(trust=True, crisis=True))
        self.assertEqual(out["stage"], "familiar")
        self.assertEqual(out["reason_code"], "crisis_bypass")
        self.assertFalse(out["changed"])

    def test_crisis_does_not_lift_distance(self):
        prev = {"version": 1, "stage": "user_distance", "distance": "reserved",
                "resume_stage": "familiar"}
        out = R.transition(prev, sig(revoke_distance=True, crisis=True))
        self.assertEqual(out["distance"], "reserved")

    def test_crisis_precedes_source_and_signals(self):
        out = R.transition(None, sig(crisis=True, trust=True, source="quoted"))
        self.assertEqual(out["reason_code"], "crisis_bypass")
        self.assertEqual(out["stage"], "first_meeting")


class TestRepairAndRestore(unittest.TestCase):
    def test_repair_reverts_trust_one_level(self):
        prev = {"version": 1, "stage": "trust", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(repair=True))
        self.assertEqual(out["stage"], "familiar")
        self.assertEqual(out["reason_code"], "repair_revert")

    def test_repair_reverts_familiar_to_first_meeting(self):
        prev = {"version": 1, "stage": "familiar", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig(repair=True))
        self.assertEqual(out["stage"], "first_meeting")

    def test_repair_does_not_lift_reserved(self):
        prev = {"version": 1, "stage": "user_distance", "distance": "reserved",
                "resume_stage": "familiar"}
        out = R.transition(prev, sig(repair=True))
        self.assertEqual(out["distance"], "reserved")
        self.assertEqual(out["reason_code"], "repair_no_effect")

    def test_explicit_restore_after_distance(self):
        s = R.transition(None, sig(familiar=True))
        s = R.transition(s, sig(keep_distance=True))
        s = R.transition(s, sig(revoke_distance=True))
        self.assertEqual(s["stage"], "familiar")
        self.assertEqual(s["distance"], "normal")


class TestInvalidInputAndUnknown(unittest.TestCase):
    def test_none_previous(self):
        out = R.transition(None, sig())
        self.assertEqual(out["reason_code"], "initial")

    def test_non_dict_previous_reset(self):
        for bad in ("trust", 42, ["trust"], True):
            out = R.transition(bad, sig())
            self.assertEqual(out["stage"], "first_meeting")
            self.assertEqual(out["reason_code"], "invalid_previous_reset")

    def test_invalid_stage_in_previous_reset(self):
        prev = {"stage": "best_friends", "distance": "normal"}
        out = R.transition(prev, sig())
        self.assertEqual(out["stage"], "first_meeting")
        self.assertEqual(out["reason_code"], "invalid_previous_reset")

    def test_invalid_distance_in_previous_reset(self):
        prev = {"stage": "trust", "distance": "intimate"}
        out = R.transition(prev, sig())
        self.assertEqual(out["distance"], "normal")

    def test_non_dict_signals_defaults(self):
        for bad in (None, "trust", 5, ["trust"]):
            out = R.transition(None, bad)
            self.assertEqual(out["stage"], "first_meeting")
            self.assertEqual(out["reason_code"], "initial")

    def test_unknown_signal_keys_ignored(self):
        out = R.transition(None, sig(make_intimate=True, score=100, level=9))
        self.assertEqual(out["stage"], "first_meeting")

    def test_bad_source_treated_unknown(self):
        out = R.transition(None, sig(trust=True, source="hacker"))
        self.assertEqual(out["reason_code"], "non_self_source_ignored")
        self.assertEqual(out["stage"], "first_meeting")

    def test_non_bool_committed_fails_closed(self):
        out = R.transition(None, sig(trust=True, committed="yes"))
        self.assertEqual(out["reason_code"], "turn_not_committed")
        self.assertEqual(out["stage"], "first_meeting")

    def test_missing_resume_stage_defaults(self):
        prev = {"stage": "user_distance", "distance": "reserved"}  # 无 resume_stage
        out = R.transition(prev, sig(revoke_distance=True))
        self.assertEqual(out["stage"], "first_meeting")

    def test_evidence_absent_keeps_unknown(self):
        # 有上一状态但本轮无任何本人信号 → 保持，不臆测
        prev = {"version": 1, "stage": "familiar", "distance": "normal",
                "resume_stage": "first_meeting"}
        out = R.transition(prev, sig())
        self.assertEqual(out["stage"], "familiar")
        self.assertEqual(out["reason_code"], "no_signal_keep")
        self.assertFalse(out["changed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)