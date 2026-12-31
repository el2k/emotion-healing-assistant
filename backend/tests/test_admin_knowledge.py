# -*- coding: utf-8 -*-
"""知识库管理 API 测试：admin CRUD + 权限 + 校验 + 用户端/聊天检索联动。"""
import os
# 测试隔离：锁定 SQLite（与 conftest 同款，保证 python -m tests.xxx 直跑也安全）
os.environ["DATABASE_URL"] = ""
os.environ["KNOWLEDGE_SNAPSHOT_PATH"] = ""
import tempfile
import time

from fastapi.testclient import TestClient

os.environ["DB_PATH"] = os.path.join(
    tempfile.gettempdir(), f"test_healing_{int(time.time() * 1000)}.db")
os.environ["UPLOAD_DIR"] = os.path.join(
    tempfile.gettempdir(), f"test_uploads_{int(time.time() * 1000)}")
os.environ["LLM_ENABLED"] = "false"

from app.main import app  # noqa: E402
from app.knowledge_data import ARTICLES  # noqa: E402


def _admin_headers(client):
    r = client.post("/api/auth/login", json={"phone": "13800000000", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _user_headers(client, phone="13900007777"):
    r = client.post("/api/auth/register", json={
        "phone": phone, "password": "pass123", "nickname": "知识库测试"})
    if r.status_code == 409:
        r = client.post("/api/auth/login", json={"phone": phone, "password": "pass123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def publish(client, headers, aid):
    doc = client.get(f"/api/admin/knowledge/{aid}", headers=headers).json()
    response = client.post(f"/api/admin/knowledge/{aid}/review", headers=headers,
                           json={"action": "publish", "revision": doc["revision"]})
    assert response.status_code == 200, response.text


def test_knowledge_crud_and_visibility(client):
    ah = _admin_headers(client)
    uh = _user_headers(client)

    # 总览：种子文章全量入库，分类计数齐全
    r = client.get("/api/admin/knowledge", headers=ah)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["summary"]["total_articles"] == len(ARTICLES)
    assert any(c["name"] == "情绪认知" and c["count"] > 0 for c in data["categories"])

    # 新增
    r = client.post("/api/admin/knowledge", headers=ah, json={
        "title": "测试文章：呼吸练习补充", "category": "减压练习",
        "tags": "呼吸,测试", "summary": "测试摘要",
        "content": "## 练习步骤\n- 第一步坐稳\n- 第二步慢呼吸",
        "source": "测试来源", "read_minutes": 2,
    })
    assert r.status_code == 200, r.text
    aid = r.json()["id"]

    # 草稿不出现在公开详情，显式发布后才可读。
    assert client.get(f"/api/knowledge/articles/{aid}", headers=uh).status_code == 404
    publish(client, ah, aid)
    # 管理端搜索命中 + 用户端列表/详情可见
    r = client.get("/api/admin/knowledge", headers=ah, params={"q": "呼吸练习补充"})
    assert r.json()["total"] == 1
    r = client.get("/api/knowledge/articles", headers=uh, params={"q": "呼吸练习补充"})
    assert r.json()["total"] == 1
    r = client.get(f"/api/knowledge/articles/{aid}", headers=uh)
    assert r.status_code == 200
    assert "第二步慢呼吸" in r.json()["content"]

    # 编辑：用户端详情即时反映（聊天 RAG 同样实时读库）
    r = client.put(f"/api/admin/knowledge/{aid}", headers=ah,
                   json={"revision": 2, "content": "## 练习步骤\n- 改为四步呼吸法"})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/knowledge/articles/{aid}", headers=uh)
    assert "第二步慢呼吸" in r.json()["content"]
    publish(client, ah, aid)
    assert "四步呼吸法" in client.get(f"/api/knowledge/articles/{aid}", headers=uh).json()["content"]

    # 聊天参考检索：编辑必然命中的既有文章（4-7-8 呼吸法），检索段落立即用新内容
    r = client.get("/api/admin/knowledge", headers=ah, params={"q": "4-7-8", "page_size": 50})
    breathe_id = next(a["id"] for a in r.json()["items"] if a["title"].startswith("4-7-8"))
    r = client.put(f"/api/admin/knowledge/{breathe_id}", headers=ah,
                   json={"revision": client.get(f"/api/admin/knowledge/{breathe_id}", headers=ah).json()["revision"],
                         "content": "## 呼吸练习步骤\n- 测试标记：四步呼吸法"})
    assert r.status_code == 200, r.text
    from app.database import SessionLocal
    publish(client, ah, breathe_id)
    from app.services import knowledge_retrieval
    db = SessionLocal()
    try:
        hit = knowledge_retrieval.retrieve(db, "焦虑", "求助", trajectory_level=0)
        assert hit["hit"]
        mine = next(a for a in hit["articles"] if a["id"] == breathe_id)
        assert "测试标记" in mine["section"]
    finally:
        db.close()

    # 已发布文章可停用，保留版本与阅读量。
    assert client.delete(f"/api/admin/knowledge/{aid}", headers=ah).status_code == 409
    r = client.post(f"/api/admin/knowledge/{aid}/review", headers=ah,
                    json={"action": "disable", "revision": 4})
    assert r.status_code == 200
    assert client.get(f"/api/knowledge/articles/{aid}", headers=uh).status_code == 404


def test_knowledge_validation_and_permission(client):
    ah = _admin_headers(client)
    uh = _user_headers(client, "13900008888")

    # 普通用户禁止访问管理端知识库接口
    assert client.get("/api/admin/knowledge", headers=uh).status_code == 403
    assert client.post("/api/admin/knowledge", headers=uh, json={
        "title": "x", "category": "减压练习", "content": "x"}).status_code == 403

    base = {"title": "校验文章", "category": "减压练习", "content": "正文"}
    # 空白标题 / 空白正文 → 400
    r = client.post("/api/admin/knowledge", headers=ah, json={**base, "title": "   "})
    assert r.status_code == 400
    r = client.post("/api/admin/knowledge", headers=ah, json={**base, "content": "  \n "})
    assert r.status_code == 400
    # 越界字段 → 422
    assert client.post("/api/admin/knowledge", headers=ah,
                       json={**base, "read_minutes": 0}).status_code == 422
    assert client.post("/api/admin/knowledge", headers=ah,
                       json={**base, "title": "长" * 121}).status_code == 422
    assert client.post("/api/admin/knowledge", headers=ah,
                       json={"title": "缺正文", "category": "减压练习"}).status_code == 422

    # 空更新 → 400；不存在的文章 → 404
    aid = client.post("/api/admin/knowledge", headers=ah, json=base).json()["id"]
    assert client.put(f"/api/admin/knowledge/{aid}", headers=ah, json={}).status_code == 400
    assert client.put("/api/admin/knowledge/999999", headers=ah,
                      json={"title": "x"}).status_code == 404
    client.delete(f"/api/admin/knowledge/{aid}", headers=ah)


if __name__ == "__main__":
    with TestClient(app) as client:
        test_knowledge_crud_and_visibility(client)
        test_knowledge_validation_and_permission(client)
    print("知识库管理 API 测试全部通过")