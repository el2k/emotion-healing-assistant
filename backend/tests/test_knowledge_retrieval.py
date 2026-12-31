"""Contract for chat retrieval. All examples are synthetic, no provider or shared DB."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import personas
from app.emotion import rule_engine
from app.knowledge_data import ARTICLES
from app.models import KnowledgeArticle
from app.services import dialogue_engine, knowledge_retrieval as kb, llm_reply
from test_dialogue_engine_v3 import account, send, session
from test_role_trace import trace


# None means do not look up anything. Empty string means look up but abstain.
CASES = [
    ("我最近睡不着，有什么办法吗？", "七条睡眠卫生"),
    ("睡前脑子一直在想明天的事情，怎么才能停下来？", "清空清单"),
    ("教我怎么写情绪日记。", "三栏记录法"),
    ("什么是情绪粒度？", "什么是情绪粒度"),
    ("焦虑是什么？", "焦虑的原始任务"),
    ("我很焦虑，教我一个呼吸练习。", "步骤"),
    ("帮我想想怎么拒绝同事加班的要求。", ""),
    ("和朋友吵架后，怎么开口和好？", ""),
    ("我总是拖到最后一刻才开始做事，怎么办？", ""),
    ("我很焦虑，明天有面试，能帮我准备一下吗？", ""),
    ("我失眠好几天了，只想让你听我说。", None),
    ("帮我给同事写条微信，请他别在下班后打电话。", None),
]


EXTRA = [
    ("能不能教我做渐进式肌肉放松？", "步骤（约 10 分钟）"),
    ("最近总是难以入睡，有没有办法调整一下？", "七条睡眠卫生"),
    ("朋友问我“什么是正念？”，我就是想说说。", None),
    ("别给我建议，我只是想说说最近睡不好。", None),
    ("请替我给老师写一封邮件，说明我昨天失眠了。", None),
    ("换个话题吧，不再说睡眠了。", None),
    ("我不想练呼吸，教我一下五感法。", "练习步骤"),
    ("什么是「情绪粒度」？", "什么是情绪粒度"),
]


@pytest.fixture
def library():
    engine = create_engine("sqlite://")
    KnowledgeArticle.__table__.create(engine)
    with Session(engine) as db:
        db.add_all(KnowledgeArticle(**a) for a in ARTICLES)
        db.commit()
        yield db
    engine.dispose()


def preview(pid, msg):
    return dialogue_engine.preview(pid, personas.get(pid)["rhythm"], [msg])["results"][0]


@pytest.mark.parametrize("message,expected", CASES + EXTRA)
def test_permissions_and_first_section(library, message, expected):
    for p in personas.PERSONAS:
        row = preview(p["id"], message)
        assert row["kb"] == (expected is not None), (p["id"], row["behavior"])
    if expected is None:
        return
    e = rule_engine.analyze(message)
    result = kb.retrieve(library, e["emotion_type"], "求助", message=message)
    if not expected:
        assert result["status"] == "miss" and not result["prompt"] and not result["articles"]
        return
    assert result["status"] == "hit"
    article, = result["articles"]
    assert expected in article["section_title"]
    if expected == "步骤":
        assert "头晕" in result["prompt"]


@pytest.mark.parametrize("stream", [False, True])
def test_chat_permissions_trace_and_prompt(client, monkeypatch, stream):
    h = account(client, 876 + int(stream))
    seen = []

    async def chat(messages, *, scene, **kwargs):
        if scene == "reply":
            seen.append(messages)
            return "好。", {}
        return None, {}

    async def chunks(messages, **kwargs):
        seen.append(messages)
        yield {"type": "delta", "text": "好。"}
        yield {"type": "done", "content": "好。", "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", chat)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)
    for idx, status in [(0, "hit"), (6, "miss"), (10, "skip")]:
        msg = CASES[idx][0]
        seen.clear()
        result = send(client, h, session(client, h, "anime"), msg, stream)
        nodes = trace(client, h, result)
        node = nodes["KNOWLEDGE_RETRIEVAL"]
        assert msg not in str(node)
        assert node["output"]["status"] == status
        assert node["output"]["reason"]
        assert seen
        context = [m["content"] for m in seen[0] if m["role"] == "system" and "【参考资料" in m["content"]]
        if status == "hit":
            assert nodes["DIALOG_FLOW"]["detail"]["initial_intent"] == "倾诉"
            assert node["input"]["intent"] == "求助"
            article, = node["output"]["articles"]
            assert article["section_title"] == "七条睡眠卫生"
            assert len(context) == 1 and article["section"] in context[0]
        else:
            assert not context


@pytest.mark.parametrize("msg,heading,notice", [
    ("怎么练习4-7-8呼吸法？", "步骤", "头晕"),
    ("怎么陪伴抑郁的朋友？", "可以说的话", ""),
    ("怎么写三栏记录法？", "三栏记录法", ""),
    ("教我怎么处理惊恐发作。", "发作时可以做的四件事", "请先就医"),
    ("怎么做行为激活？", "小到不可能失败的清单", "请注意"),
    ("我想学肌肉放松，怎么做？", "步骤", "伤痛"),
    ("什么时候需要专业帮助？", "值得认真对待的信号", ""),
    ("什么是正念？", "澄清一个误解", ""),
    ("讲讲焦虑是什么。", "焦虑的原始任务", ""),
    ("睡前满脑子都是明天的安排，有什么办法？", "清空清单", ""),
])
def test_targeted_queries(library, msg, heading, notice):
    assert preview("nuan", msg)["kb"]
    hit = kb.retrieve(library, "中性", "求助", message=msg)
    article, = hit["articles"]
    assert heading in article["section_title"]
    assert notice in article["section"]


@pytest.mark.parametrize("msg", [
    "我不想练习呼吸法，能换一个吗？",
    "我最近失眠，帮我想想怎么请假。",
    "朋友问我「什么是情绪粒度？」",
    "我很焦虑，帮我准备面试。",
])
def test_do_not_inject_unrelated_or_declined_topics(library, msg):
    result = kb.retrieve(library, "焦虑", "求助", 2, message=msg)
    assert not result["prompt"] and not result["hit"]


@pytest.mark.parametrize("msg", ["怎么做都不对。", "怎么写都不满意。", "怎么安慰都没用。"])
def test_rhetorical_frustration_is_not_a_method_request(msg):
    assert not preview("nuan", msg)["kb"]


def test_more_relevant_new_article_beats_older_and_edit_is_immediate(library):
    first = KnowledgeArticle(title="生活技巧", category="测试", tags="复习计划", content="## 方法\n泛泛的资料")
    best = KnowledgeArticle(title="复习计划", category="测试", tags="复习计划",
                            content="## 背景\n略\n## 方法\n先列出要复习的章节。")
    library.add_all([first, best])
    library.commit()
    def search():
        return kb.retrieve(library, "中性", "求助", message="请帮我做复习计划。")
    assert search()["articles"][0]["id"] == best.id
    assert "章节" in search()["prompt"]
    best.content = "## 步骤\n先看目录。"
    library.commit()
    assert "目录" in search()["prompt"]
    best.content = "## 步骤\n" + "甲" * 410 + "\n## 注意事项\n必要提醒必须和正文一起返回。"
    library.commit()
    result = search()
    assert result["status"] == "miss" and not result["prompt"]


def test_no_conflicting_action_under_sustained_stress(client, monkeypatch):
    from app.services import dialog_flow

    h = account(client, 878)
    sid = session(client, h, "hinata")
    original = dialog_flow.compute_trajectory

    def stressed(*args, **kwargs):
        return dict(original(*args, **kwargs), level=2, dominant_emotion="焦虑", consecutive_neg=3)

    monkeypatch.setattr(dialog_flow, "compute_trajectory", stressed)
    refused = send(client, h, sid, "我很难过，别跟我推荐呼吸练习。")
    assert not refused.get("action")
    for n in (2, 9, 10, 11):
        result = send(client, h, sid, CASES[n][0])
        assert not result.get("action")
        node = trace(client, h, result)["KNOWLEDGE_RETRIEVAL"]["output"]
        assert node["status"] == {2: "hit", 9: "miss", 10: "skip", 11: "skip"}[n]


def test_crisis_does_not_enter_normal_retrieval(client, monkeypatch):
    h = account(client, 879)
    monkeypatch.setattr(kb, "retrieve", lambda *a, **kw: pytest.fail("ordinary retrieval"))
    result = send(client, h, session(client, h, "nuan"), "我好想消失")
    assert result["action"]["kind"] == "crisis"
    assert trace(client, h, result)["KNOWLEDGE_RETRIEVAL"]["output"]["status"] == "skip"
