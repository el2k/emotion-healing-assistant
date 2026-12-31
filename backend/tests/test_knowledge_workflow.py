"""Exercise the editor against an isolated, upgraded SQLite database."""
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app import database, main
from app.knowledge_data import ARTICLES
from app.models import KnowledgeArticle, KnowledgeRevision
from app.routers.knowledge import seed_articles
from app.services import dialog_flow, knowledge_retrieval
from test_admin_knowledge import _admin_headers, _user_headers

ROOT = "/api/admin/knowledge"


@pytest.fixture
def site(client, monkeypatch, tmp_path):
    from app.routers import chat
    # Separate connections for the async trace writer, streams and HTTP reads.
    engine = create_engine(f"sqlite:///{tmp_path / 'workflow.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal",
                        database.sessionmaker(bind=engine, autoflush=False))
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE knowledge_articles (
            id INTEGER PRIMARY KEY, title VARCHAR(120) NOT NULL, category VARCHAR(32),
            tags VARCHAR(200), summary VARCHAR(300), content TEXT, source VARCHAR(200),
            read_minutes INTEGER, views INTEGER, created_at DATETIME)"""))
        # Populate the pre-migration table, including an administrator edit.
        conn.execute(text("""INSERT INTO knowledge_articles
            (title,category,tags,summary,content,source,read_minutes,views) VALUES
            (:title,:category,:tags,:summary,:content,:source,:read_minutes,51)"""), ARTICLES)
        conn.execute(text("UPDATE knowledge_articles SET content='保留旧库手工修改' WHERE id=1"))
    database.init_db()
    database.init_db()
    monkeypatch.setattr(main, "SessionLocal", database.SessionLocal)
    monkeypatch.setattr(chat, "SessionLocal", database.SessionLocal)
    main._seed_admin()
    yield client, _admin_headers(client), _user_headers(client), engine
    engine.dispose()


def sample():
    return dict(stable_key="work.boundary", title="工作沟通", kind="scene", category="职场",
                content="先给出可以处理的时间。", source="测试材料", source_url="https://example.org/source",
                scene=dict(triggers="加班,临时加活", excludes="取消加班,不谈加班",
                           example="明天上午可以处理。", caution="按实际日程调整。"))


def review(client, headers, doc, action="publish", **extra):
    response = client.post(f"{ROOT}/{doc['id']}/review", headers=headers,
                           json=dict(revision=doc["revision"], action=action, **extra))
    assert response.status_code == 200, response.text
    return response.json()


def test_old_database_snapshot_and_restore(site):
    client, admin, user, engine = site
    path = ROOT + "/1"
    public = "/api/knowledge/articles/1"
    doc = client.get(path, headers=admin).json()
    assert doc["revision"] == doc["live_revision"] == 1 and doc["views"] == 51
    assert doc["content"] == "保留旧库手工修改"
    draft = client.put(path, headers=admin, json={"revision": 1, "content": "管理员已修订"}).json()
    assert draft["status"] == "draft"
    assert client.put(path, headers=admin, json={"revision": 1, "content": "过期"}).status_code == 409
    assert client.get(public, headers=user).json()["content"] == doc["content"]
    published = review(client, admin, draft)
    assert client.get(public, headers=user).json()["content"] == "管理员已修订"
    restored = review(client, admin, published, "restore", number=1)
    assert restored["content"] == doc["content"]
    assert client.get(public, headers=user).json()["content"] == "管理员已修订"
    published = review(client, admin, restored)
    assert published["views"] == 54
    assert client.get(public, headers=user).json()["content"] == doc["content"]
    disabled = review(client, admin, published, "disable")
    assert disabled["status"] == "disabled"
    assert client.get(public, headers=user).status_code == 404
    with Session(engine) as db:
        seed_articles(db)
        assert not dialog_flow.find_article(db, "情绪不是敌人")
        assert db.query(KnowledgeArticle).count() == 18
        assert db.query(KnowledgeRevision).count() == 6
    versions = client.get(path + "/history", headers=admin).json()["items"]
    assert versions[-1]["action"] == "legacy" and versions[0]["actor_id"]


def test_batch_preview_conflict_and_scene_access(site):
    client, admin, user, engine = site
    item = sample()
    def batch(items, token=None):
        return client.post(ROOT + "/import", headers=admin, json=dict(items=items, token=token))
    plan = batch([item]).json()
    assert plan["items"][0]["outcome"] == "add"
    assert client.get(ROOT, headers=admin).json()["total"] == 18
    assert batch([{**item, "title": "changed"}], plan["token"]).status_code == 409
    assert batch([item], plan["token"]).json()["applied"] == 1
    assert batch([item], plan["token"]).status_code == 409
    assert batch([item]).json()["items"][0]["outcome"] == "skip"
    for changed in [dict(item, content="替换"), dict(item, stable_key="another")]:
        assert batch([changed]).json()["items"][0]["outcome"] == "conflict"
    assert all(i["outcome"] == "conflict" for i in batch([item,item]).json()["items"])
    listing = client.get(ROOT, headers=admin, params={"state":"draft", "kind":"scene"}).json()
    card, = listing["items"]
    def search(msg="帮我想想怎么拒绝同事加班的要求。", draft_id=None):
        res = client.post(ROOT+"/search", headers=admin, json=dict(message=msg, draft_id=draft_id))
        assert res.status_code == 200, res.text
        return res.json()
    assert search()["status"] == "miss"
    trial = search(draft_id=card["id"])
    assert trial["hit"] and item["scene"]["caution"] in trial["articles"][0]["section"]
    assert search()["status"] == "miss"
    enabled = review(client, admin, card)
    assert search()["hit"]
    assert not search("帮我想想怎么取消加班。")["hit"]
    assert search("加班又没通知我，别给我建议。")["status"] == "skip"
    with Session(engine) as db:
        result = knowledge_retrieval.retrieve(db, "中性", "求助", message="帮我想想怎么拒绝同事加班的要求。")
        assert result["articles"] == search()["articles"]
        assert item["scene"]["example"] in result["prompt"]
        assert not dialog_flow.find_article(db, item["title"])
    assert client.get("/api/knowledge/articles", headers=user).json()["total"] == 18
    assert client.get("/api/knowledge/articles/"+str(card["id"]), headers=user).status_code == 404
    review(client, admin, enabled, "disable")
    assert not search()["hit"]


def test_review_validation_and_access(site):
    client, admin, user, _ = site
    data = sample()
    del data["stable_key"]
    for path, body in [("/search", {"message":"失眠怎么办？"}), ("/import", {"items":[sample()]}),
                       ("/1/review", {"action":"disable","revision":1})]:
        assert client.post(ROOT+path, json=body, headers=user).status_code == 403
    assert client.get(ROOT+"/1/history", headers=user).status_code == 403
    assert client.post(ROOT, headers=admin, json=dict(data, source_url="javascript:bad")).status_code == 400
    assert client.post(ROOT, headers=admin, json=dict(data, status="published")).status_code == 422
    for changes in [dict(source_url=""), dict(content="长"*420), dict(source="")]:
        draft = client.post(ROOT, headers=admin, json=dict(data, **changes)).json()
        path = ROOT + "/" + str(draft["id"])
        assert client.post(path+"/review", headers=admin,
                           json={"action":"publish","revision":1}).status_code == 400
        assert client.delete(path, headers=admin).status_code == 200


# Three paraphrases and one counterexample per card, via the actual admin endpoint.
SCENE_CASES = {
    "sleep.replay": ("我一躺下就复盘今天说过的话，怎么办？", "怎么才能不在睡前反复想白天的对话？", "晚上反复回想同事说的话，我该怎么办", "睡前复盘会的会议纪要怎么整理？"),
    "sleep.tomorrow": ("躺下就开始盘算明天没做完的事，怎么停下来？", "睡前怕忘了第二天的安排，有什么办法吗？", "一躺下就担心明天的工作，有什么办法吗", "我睡前担心明天，不想写下来，还有别的办法吗？"),
    "work.extra": ("如何拒绝临时加班？", "主管又给我加活，怎么婉拒比较好？", "快走了又被临时塞活，怎么拒绝？", "临时加班的加班费怎么算？"),
    "work.messages": ("领导下班后还发工作消息，我该怎么办？", "怎么跟同事约定下班后的消息什么时候回？", "老板半夜发工作消息，怎么跟他谈？", "值班期间下班后还要回消息，怎么交接？"),
    "conflict.restart": ("怎样与朋友和好？", "我跟室友吵完架，怎么开口？", "我和闺蜜闹翻了，怎样和她和好？", "吵架后对方威胁我，我该怎么办？"),
    "conflict.request": ("我该怎么表达不满？", "怎么提意见不伤人？", "如何说出不舒服又不伤感情？", "怎么写一封表达不满的投诉信？"),
    "task.start": ("怎么开始拖延的任务？", "项目太大，我该从哪里下手？", "任务太多挤在一起，该怎么开始？", "怎么在系统任务管理器里找进程？"),
    "task.rough": ("我总怕做不好就一直拖，怎么办？", "报告迟迟不敢写，有什么办法吗？", "我怕写不好一直没动笔，怎么办", "怕做错手术，怎么复核？"),
    "exam.stuck": ("一进考场就发慌，怎么办？", "考试时脑子一片空白怎么应对？", "一考试就脑子发蒙怎么办", "不能跳题的考试紧张怎么办？"),
    "interview.prepare": ("很焦虑，帮我准备面试内容", "面试怎么准备才有重点？", "明天去应聘，应该准备些什么？", "面试准备穿什么好？"),
    "emotion.mixed": ("怎么分清是委屈还是生气？", "我又气又委屈，怎么理清自己的感觉？", "怎样分辨委屈和愤怒？", "朋友又气又委屈，怎么安慰她？"),
    "emotion.entry": ("第一次写三栏日记，怎么下笔？", "写日记时，如何区分想法和感受？", "我想记录心情，怎么开始？", "三栏日记的排版怎么做？"),
}


# Release review. Each row starts with a supported request, then near misses.
REVIEW_CASES = {
    "sleep.replay": (
        "躺下就回想白天说错的话，怎么才能放下？",
        "躺下就想起明天要做的事，怎么办？",
        "睡前一直想吃东西，怎么办？",
    ),
    "sleep.tomorrow": (
        "睡前老想明天的安排，怎么办？",
        "睡前怕忘了吃药，怎么补服？",
        "盘算明天股票怎么买，有什么建议？",
    ),
    "work.extra": (
        "临时加活怎么拒绝？",
        "怎么申请临时加班？",
        "如何计算临时加班工资？",
    ),
    "work.messages": (
        "休息日回消息太累，怎么跟领导谈？",
        "下班后还发消息给前任，怎么办？",
        "下班后消息提醒怎么关闭？",
    ),
    "conflict.restart": (
        "室友吵架后，怎么开口才好？",
        "他拿刀吓我，如何和朋友和好？",
        "吵完架对方明确说不要联系了，怎么开口？",
        "他不想再和我联系了，怎样与朋友和好？",
        "我不敢联系他，吵架后怎么开口？",
    ),
    "conflict.request": (
        "怎么表达自己的不满又不带责备？",
        "医生问诊时怎么说出不舒服的位置？",
        "他摔东西还推了我，怎么表达不满？",
    ),
    "task.start": (
        "论文无从下手，我该怎么办？",
        "如何启动任务管理器？",
        "项目太大，怎么打包上传？",
    ),
    "task.rough": (
        "怕写不好，不敢动笔，怎么办？",
        "第一次带娃怕做不好怎么办？",
        "我怕做不好心肺复苏，怎么办？",
    ),
    "exam.stuck": (
        "考场紧张怎么办？",
        "一考试就肚子疼怎么办？",
        "一考试就想作弊怎么办？",
        "考试紧张到胸口痛，怎么办？",
    ),
    "interview.prepare": (
        "面试应该准备哪些经历，有什么建议？",
        "面试准备带什么材料？",
        "如何准备面试官要提的问题，我是招聘方。",
    ),
    "emotion.mixed": (
        "我觉得委屈又生气，怎么分清？",
        "如何判断他是委屈还是生气？",
        "小孩又气又委屈，怎样安慰他？",
    ),
    "emotion.entry": (
        "心情日记怎么开始写？",
        "怎么向朋友表达自己的想法和感受？",
        "请推荐记录心情的手机软件。",
    ),
}


def test_curated_scenes(site):
    client, admin, _, _engine = site
    file = Path(__file__).resolve().parents[1] / "seed" / "knowledge-scenes.json"
    items = json.loads(file.read_text(encoding="utf-8"))
    assert len(items) == len(SCENE_CASES) == 12
    assert {row["stable_key"] for row in items} == SCENE_CASES.keys()

    def post(path, **body):
        response = client.post(ROOT + path, headers=admin, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    plan = post("/import", items=items)
    assert all(row["outcome"] == "add" for row in plan["items"])
    assert post("/import", items=items, token=plan["token"])["applied"] == len(items)
    assert all(row["outcome"] == "skip" for row in post("/import", items=items)["items"])
    drafts = client.get(ROOT, headers=admin, params={"state": "draft", "kind": "scene"}).json()["items"]
    assert len(drafts) == len(items)
    docs = {row["stable_key"]: row for row in drafts}

    def top(message, draft_id=None):
        res = post("/search", message=message, draft_id=draft_id)
        return res["articles"][0] if res["hit"] else {"kind": res["status"], "title": ""}

    errors = []
    for key, (*positive, negative) in SCENE_CASES.items():
        doc = docs[key]
        for msg in positive:
            assert top(msg)["kind"] != "scene"
            result = top(msg, doc["id"])
            if result.get("id") != doc["id"]:
                errors.append((key, msg, result["kind"], result["title"]))
    for doc in drafts:
        review(client, admin, doc)
    for item in items:
        key = item["stable_key"]
        *positive, negative = SCENE_CASES[key]
        for msg in positive:
            result = top(msg)
            if result.get("id") != docs[key]["id"]:
                errors.append((key, msg, result["kind"], result["title"]))
            else:
                assert item["scene"]["caution"] in result["section"]
                assert item["scene"]["example"] in result["section"]
        result = top(negative)
        if result["kind"] == "scene":
            errors.append((key, negative, "false positive", result["title"]))
    assert not errors, errors
    assert REVIEW_CASES.keys() == docs.keys()
    for key, (positive, *excluded) in REVIEW_CASES.items():
        assert top(positive).get("id") == docs[key]["id"], positive
        for msg in excluded:
            assert top(msg)["kind"] != "scene", msg
    for msg in (
        "临时加班很烦，我只想倾诉，别给建议。",
        "朋友问我，面试怎么准备？",
        "他教我怎么准备面试。",
        "我不知道怎么准备面试，只想吐槽。",
        "面试怎么准备都没用。",
        "她说“怎样与朋友和好？”",
    ):
        assert top(msg)["kind"] == "skip", msg
    assert top("帮我写一条下班后消息不回复的微信。")["kind"] == "skip"
    assert top("教我怎么写情绪日记里的三栏日记")["kind"] == "article"

    # A background scene cannot outrank an explicit new topic, even if it
    # matches a longer trigger. A vague follow-up still needs its context.
    for msg, key in {
        "工作量太大，如何拒绝临时加班？": "work.extra",
        "临时加班，怎么拒绝？": "work.extra",
        "临时加班，怎么准备面试？": "interview.prepare",
        "怎么准备面试？我很焦虑": "interview.prepare",
        "工作量太大，怎样和朋友和好？": "conflict.restart",
        "之前写过情绪日记，怎么准备面试？": "interview.prepare",
        "下班后还发微信，怎么办？": "work.messages",
    }.items():
        assert top(msg).get("id") == docs[key]["id"], msg
    assert top("临时加班，如何改善失眠？")["kind"] == "article"
    for msg in (
        "下班后还发烧，怎么办？",
        "睡前总怕房门没锁，怎么办？",
        "被临时塞给我一只小猫，怎么办？",
        "如何和朋友和好，对方打过我",
        "对方动手了，怎样和朋友和好？",
        "他发来“我会打你”的威胁，怎样和朋友和好？",
        "临时加班，怎么拒绝借钱？",
        "怎么处理面试准备时的紧张？",
    ):
        assert top(msg)["kind"] == "miss", msg


def test_knowledge_insights_and_owner_feedback(site):
    from datetime import datetime, timedelta, timezone
    from app.models import AgentTraceLog
    from test_dialogue_engine_v3 import session, send
    from test_role_trace import trace

    client, admin, user, engine = site
    path = ROOT + "/insights"
    assert client.get(path, headers=user).status_code == 403
    assert client.get(path + "?days=31", headers=admin).status_code == 422
    assert client.post(ROOT + "/search", headers=admin, json={"message": "什么是焦虑"}).status_code == 200

    def report(days=7):
        response = client.get(path, headers=admin, params={"days": days})
        assert response.status_code == 200
        return response.json()

    assert not any(report()["totals"].values())
    sid = session(client, user)
    urls = []
    for i, msg in enumerate(("我最近睡不着，有什么办法吗？", "如何拒绝临时加班？", "先听我说就好。")):
        result = send(client, user, sid, msg, stream=(i == 1))
        node = trace(client, user, result)["KNOWLEDGE_RETRIEVAL"]
        assert node["output"]["status"] == ("hit", "miss", "skip")[i]
        urls.append("/api/chat/trace/" + result["reply"]["trace_id"])
    hit, miss, skip = urls
    assert report()["totals"] == dict(hit=1, miss=1, skip=1, relevant=0, irrelevant=0)
    assert {row["topic"] for row in report()["topics"]} == {"睡眠", "职场沟通"}

    def vote(url, value, headers=user):
        return client.put(url + "/knowledge-feedback", headers=headers, json={"vote": value})

    assert vote(hit, "invalid").status_code == 422
    assert vote(hit, "irrelevant", admin).status_code == 404
    assert vote(miss, "irrelevant").status_code == 404
    assert vote(skip, "irrelevant").status_code == 404
    for value in ("irrelevant", "irrelevant", "relevant", None):
        assert vote(hit, value).status_code == 200
        assert client.get(hit, headers=user).json()["knowledge_feedback"]["vote"] == value
        summary = report()
        assert summary["totals"]["relevant"] == int(value == "relevant")
        assert summary["totals"]["irrelevant"] == int(value == "irrelevant")
        ref, = summary["references"]
        assert ref["revision"] == 1 and ref["irrelevant"] == int(value == "irrelevant")
        assert "我最近睡不着" not in str(summary) and hit.split("/")[-1] not in str(summary)
    with Session(engine) as db:
        db.query(AgentTraceLog).filter_by(kb_status="hit").update({
            "created_at": datetime.now(timezone.utc) - timedelta(days=12)})
        db.commit()
    assert report()["totals"]["hit"] == 0
    assert report(30)["totals"]["hit"] == 1
    assert client.delete(f"/api/chat/sessions/{sid}", headers=user).status_code == 200
    assert not any(report(30)["totals"].values())
    assert vote(hit, "relevant").status_code == 404


@pytest.mark.parametrize("stream", [False, True])
def test_scene_release_in_chat(site, monkeypatch, stream):
    from app.services import llm_reply
    from test_dialogue_engine_v3 import session, send
    from test_role_trace import trace

    client, admin, user, _ = site
    file = Path(__file__).resolve().parents[1] / "seed" / "knowledge-scenes.json"
    cards = json.loads(file.read_text(encoding="utf-8"))
    seen = []

    async def reply(messages, *, scene, **kwargs):
        if scene == "reply":
            seen.append(messages)
            return "好的。", {}
        return None, {}

    async def chunks(messages, **kwargs):
        seen.append(messages)
        yield {"type": "delta", "text": "好的。"}
        yield {"type": "done", "content": "好的。", "usage": {}}

    monkeypatch.setattr(llm_reply.llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_reply.llm_client, "chat", reply)
    monkeypatch.setattr(llm_reply.llm_client, "chat_stream", chunks)

    def ask(msg):
        seen.clear()
        result = send(client, user, session(client, user, "nuan"), msg, stream)
        node = trace(client, user, result)["KNOWLEDGE_RETRIEVAL"]["output"]
        assert seen
        context = [m["content"] for m in seen[0] if m["role"] == "system" and "【参考资料" in m["content"]]
        return node, context

    card = next(c for c in cards if c["stable_key"] == "work.extra")
    msg = REVIEW_CASES[card["stable_key"]][0]
    data = {k: v for k, v in card.items() if k != "stable_key"}
    draft = client.post(ROOT, headers=admin, json=data).json()
    node, context = ask(msg)
    assert node["status"] == "miss" and not context
    live = review(client, admin, draft)
    node, context = ask(msg)
    hit, = node["articles"]
    assert hit["id"] == draft["id"] and hit["revision"] == live["revision"]
    assert hit["kind"] == "scene" and card["scene"]["caution"] in hit["section"]
    assert len(context) == 1 and hit["section"] in context[0]
    review(client, admin, live, "disable")
    node, context = ask(msg)
    assert node["status"] == "miss" and not context
