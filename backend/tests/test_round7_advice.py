"""Only unambiguous descriptive uses should bypass the advice guard."""
import pytest

from app.services.llm_reply import _policy_violation


@pytest.mark.parametrize("description,advice", [
    ("你还在纠结要不要报名。", "要不要明天再报名？"),
    ("下班散步的时候碰见同事了。", "今晚去散步吧。"),
    ("你应该挺舍不得这地方的。", "你应该向她解释清楚。"),
    ("你提的那个办法真有意思。", "我建议你先离开。"),
    ("连练习册都湿透了。", "你可以换个地方练习。"),
    ("你可以的。", "你可以明天再决定。"),
    ("散步确实舒服。", "所以你去散个步吧。"),
    ("要不是下雨就看不到彩虹了。", "要不今天先不去了？"),
    ("练习了这么久，难怪舍不得。", "早点休息吧。"),
])
def test_only_descriptive_clause_exempted(description, advice):
    policy = {"allow_advice": False, "allow_question": True}
    assert not _policy_violation(description, policy)
    for reply in [advice, description + advice]:
        assert _policy_violation(reply, policy) == "advice_not_allowed"
        assert not _policy_violation(reply, dict(policy, allow_advice=True))


def test_no_permission_to_question():
    assert _policy_violation("你还在纠结要不要报名？", {
        "allow_advice": False, "allow_question": False}) == "question_not_allowed"
