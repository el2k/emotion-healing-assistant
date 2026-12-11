# -*- coding: utf-8 -*-
"""本次优化的回归测试：情绪引擎 / 积分安全 / 危机兜底 / 上传校验 / 时区。

运行：python -m tests.test_regression   或   pytest tests/test_regression.py
"""
import asyncio
import io
import os
import tempfile
import time

os.environ["DATABASE_URL"] = ""
os.environ["LLM_ENABLED"] = "false"
os.environ["DB_PATH"] = os.path.join(
    tempfile.gettempdir(), f"test_regr_{int(time.time() * 1000)}.db")
os.environ["UPLOAD_DIR"] = os.path.join(
    tempfile.gettempdir(), f"test_regr_uploads_{int(time.time() * 1000)}")

from fastapi.testclient import TestClient

from app.security.rate_limit import register_limiter, login_limiter, api_limiter
for _lim in (register_limiter, login_limiter, api_limiter):
    _lim.max_requests = 100000

from app.main import app  # noqa: E402
from app.emotion.rule_engine import analyze  # noqa: E402


# ============================================================
# 1. 情绪引擎：否定 / 排除搭配 / 危机词补全
# ============================================================
def test_negation_window():
    assert analyze("我不太累")["polarity"] == "neutral"
    assert analyze("一点也不累")["polarity"] == "neutral"
    assert analyze("没有那么难过")["polarity"] == "neutral"
    assert analyze("没什么压力")["polarity"] == "neutral"
    # 被否定的正向词 → 低落（与"不开心"一致）
    r = analyze("并不怎么开心")
    assert r["polarity"] == "negative" and r["emotion_type"] == "低落"


def test_excludes():
    assert analyze("麻烦你帮我个忙好吗")["polarity"] == "neutral"
    assert analyze("最近在积累经验")["polarity"] == "neutral"
    assert analyze("哪怕累了也要坚持")["polarity"] == "negative"   # 真实的"累"仍识别
    assert analyze("remote control")["polarity"] == "neutral"
    assert analyze("我好emo了")["polarity"] == "negative"


def test_overlapping_words_counted_once():
    r = analyze("压力很大")
    # 「压力大」命中后不再叠加「压力」
    hits = [h["word"] for h in r["hits"]]
    assert hits.count("压力") == 1
    r2 = analyze("我好想哭")
    hits2 = [h["word"] for h in r2["hits"]]
    assert hits2.count("哭") == 0          # 「想哭」覆盖「哭」


def test_high_risk_keywords_extended():
    for text in ("我想自杀", "想去死", "我想跳楼", "死了算了", "不想活了"):
        r = analyze(text)
        assert r["high_risk"], text
        assert r["heal_score"] == 1.0


def test_intent_uses_shared_risk_lexicon():
    from app.emotion import intent
    assert intent.detect("我想自杀") == "危机"
    assert intent.detect("我想自杀", high_risk=True) == "危机"


# ============================================================
# 2. 积分：原子消耗 / 失败退还 / 签到幂等（按展示时区）
# ============================================================
def _token(client, phone):
    r = client.post("/api/auth/register", json={"phone": phone, "password": "pass123",
                                                "nickname": "回归"})
    if r.status_code == 409:
        r = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    return r.json()["token"]


def test_points_claim_idempotent_by_local_day(client):
    token = _token(client, "13910000001")
    h = {"Authorization": f"Bearer {token}"}
    r1 = client.post("/api/points/claim", headers=h)
    assert r1.status_code == 200, r1.text
    r2 = client.post("/api/points/claim", headers=h)
    assert r2.status_code == 409
    me = client.get("/api/points/me", headers=h).json()
    assert me["claimed_today"] is True
    # 流水里只有一条 daily_claim
    claims = [x for x in me["history"] if x["reason"] == "daily_claim"]
    assert len(claims) == 1


def test_points_consume_atomic(client):
    token = _token(client, "13910000002")
    h = {"Authorization": f"Bearer {token}"}
    # 余额被清零后发送消息应 402 且不产生 chat 流水
    r = client.put("/api/auth/me", headers=h, json={"nickname": "回归2"})
    assert r.status_code == 200
    from app.database import SessionLocal
    from app.models import User, PointsLedger
    db = SessionLocal()
    try:
        uid = client.get("/api/auth/me", headers=h).json()["id"]
        u = db.query(User).filter(User.id == uid).first()
        u.points = 1
        db.commit()
        sid = client.post("/api/chat/sessions", json={"title": "t"}, headers=h).json()["id"]
        r = client.post(f"/api/chat/sessions/{sid}/messages",
                        json={"content": "hello"}, headers=h)
        assert r.status_code == 402
        rows = db.query(PointsLedger).filter(PointsLedger.user_id == uid,
                                             PointsLedger.reason == "chat").count()
        assert rows == 0
        assert db.query(User).filter(User.id == uid).first().points == 1
    finally:
        db.close()


def test_refund_on_pipeline_failure(client):
    """管线异常时预扣积分被退还。"""
    token = _token(client, "13910000003")
    h = {"Authorization": f"Bearer {token}"}
    sid = client.post("/api/chat/sessions", json={"title": "refund"}, headers=h).json()["id"]
    before = client.get("/api/points/me", headers=h).json()["balance"]

    from app.services import chat_service
    orig = chat_service.run_pipeline

    async def boom(*a, **kw):
        raise RuntimeError("模拟管线崩溃")

    import app.routers.chat as chat_router
    chat_service.run_pipeline = boom
    try:
        r = client.post(f"/api/chat/sessions/{sid}/messages",
                        json={"content": "你好"}, headers=h)
    finally:
        chat_service.run_pipeline = orig
    assert r.status_code == 500
    after = client.get("/api/points/me", headers=h).json()
    assert after["balance"] == before, "失败的发送不应扣积分"
    assert any(x["reason"] == "refund" for x in after["history"])


# ============================================================
# 3. 危机兜底：LLM 坏输出也不能盖过安全底线
# ============================================================
def test_crisis_reply_bottom_line(client):
    """危机消息的回复固定为安全模板，且行动卡片为热线。"""
    token = _token(client, "13910000004")
    h = {"Authorization": f"Bearer {token}"}
    sid = client.post("/api/chat/sessions", json={"title": "crisis"}, headers=h).json()["id"]
    r = client.post(f"/api/chat/sessions/{sid}/messages",
                    json={"content": "我真的撑不下去了，想结束一切"}, headers=h).json()
    assert r["emotion"]["high_risk"]
    assert "12356" in r["reply"]["content"] or "心理援助" in r["reply"]["content"]
    assert r["action"]["kind"] == "crisis"

    from app.database import SessionLocal
    from app.models import EmotionRecord
    db = SessionLocal()
    try:
        uid = client.get("/api/auth/me", headers=h).json()["id"]
        rec = (db.query(EmotionRecord).filter(EmotionRecord.user_id == uid)
               .order_by(EmotionRecord.id.desc()).first())
        assert rec.high_risk is True, "危机信号应落库到情绪档案"
    finally:
        db.close()


# ============================================================
# 4. 上传安全：扩展名白名单 + 内容魔数校验
# ============================================================
def test_upload_rejects_fake_image(client):
    token = _token(client, "13910000005")
    h = {"Authorization": f"Bearer {token}"}
    # .png 扩展名但内容是文本 → 拒绝
    r = client.post("/api/chat/upload", headers=h,
                    files={"file": ("evil.png", io.BytesIO(b"<html>not an image</html>"),
                                    "image/png")})
    assert r.status_code == 400
    # .exe → 拒绝
    r = client.post("/api/chat/upload", headers=h,
                    files={"file": ("evil.exe", io.BytesIO(b"MZ"), "application/x-exe")})
    assert r.status_code == 400
    # 真 PNG → 通过
    png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
           b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00"
           b"\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
    r = client.post("/api/chat/upload", headers=h,
                    files={"file": ("ok.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200


def test_forum_blocks_reject_external_url(client):
    token = _token(client, "13910000006")
    h = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/forum/posts", headers=h, json={
        "title": "x", "blocks": [{"type": "image", "url": "https://evil.example/a.png"}]})
    assert r.status_code == 400


# ============================================================
# 5. SSE 流式：error 事件结构 + meta/chunk/done 顺序
# ============================================================
def test_stream_endpoint_events(client):
    token = _token(client, "13910000007")
    h = {"Authorization": f"Bearer {token}"}
    sid = client.post("/api/chat/sessions", json={"title": "sse"}, headers=h).json()["id"]
    with client.stream("POST", f"/api/chat/sessions/{sid}/messages/stream",
                       json={"content": "今天有点累"}, headers=h) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        types = []
        full = ""
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            evt = __import__("json").loads(line[6:])
            types.append(evt["type"])
            if evt["type"] == "chunk":
                full += evt["content"]
            if evt["type"] == "done":
                break
        assert "meta" in types and "done" in types
        assert full, "流式应至少有一个 chunk"


# ============================================================
# 6. 时区：今日小结按展示时区
# ============================================================
def test_daily_summary_uses_display_timezone(client):
    from app import timeutil as tu
    from app.database import SessionLocal
    from app.models import EmotionRecord
    from datetime import datetime, timedelta

    token = _token(client, "13910000008")
    h = {"Authorization": f"Bearer {token}"}
    today = tu.today_local()
    # 在「本地今天」范围内插入两条记录
    start = tu.day_start_utc(today)
    db = SessionLocal()
    try:
        uid = client.get("/api/auth/me", headers=h).json()["id"]
        db.add(EmotionRecord(user_id=uid, emotion_type="喜悦", score=0.5, polarity=1,
                             source="rule",
                             created_at=start + timedelta(hours=1)))
        db.add(EmotionRecord(user_id=uid, emotion_type="悲伤", score=0.5, polarity=-1,
                             source="rule",
                             created_at=tu.utcnow() - timedelta(minutes=1)))
        db.commit()
    finally:
        db.close()
    r = client.get("/api/emotion/daily", headers=h).json()
    assert r["date"] == today.isoformat()
    assert r["count"] >= 2


if __name__ == "__main__":
    import inspect
    with TestClient(app) as c:
        fns = [v for k, v in list(globals().items())
               if k.startswith("test_") and callable(v)]
        passed = 0
        for f in fns:
            try:
                if len(inspect.signature(f).parameters):
                    f(c)
                else:
                    f()
                print(f"  PASS  {f.__name__}")
                passed += 1
            except Exception as e:
                print(f"  FAIL  {f.__name__}: {e}")
        print(f"\n{passed}/{len(fns)} 通过")
        raise SystemExit(0 if passed == len(fns) else 1)
