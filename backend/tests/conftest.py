# -*- coding: utf-8 -*-
"""pytest 共享夹具：测试环境隔离 + TestClient。

隔离项（必须在导入 app.* 之前设置）：
- DATABASE_URL 置空 → 锁定 SQLite，绝不连生产 PostgreSQL；
- LLM_ENABLED=false → 不消耗真实额度（LLM 链路用打桩单独测）；
- DB_PATH / UPLOAD_DIR 指向临时目录 → 临时库、上传文件不落真实目录；
- PAYMENT_DEMO=true → 支付确认接口走演示模式。

直接运行 `python -m tests.xxx` 时，各测试文件顶部的同款环境设置仍然生效。
"""
import os
import tempfile
import time

os.environ["DATABASE_URL"] = ""
# Standalone editor tests use the original 18-article baseline. Snapshot tests
# opt into a private copy. Never export synthetic test data to the working tree.
os.environ["KNOWLEDGE_SNAPSHOT_PATH"] = ""
os.environ["LLM_ENABLED"] = "false"
os.environ["DB_PATH"] = os.path.join(
    tempfile.gettempdir(), f"test_healing_{int(time.time() * 1000)}.db")
os.environ["UPLOAD_DIR"] = os.path.join(
    tempfile.gettempdir(), f"test_uploads_{int(time.time() * 1000)}")
os.environ["PAYMENT_DEMO"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

# 放宽限流：TestClient 共享同一 IP，会触发注册/登录/API 全局限流——
# 限流本身的正确性由 test_security.py 单独验证
from app.security.rate_limit import register_limiter, login_limiter, api_limiter  # noqa: E402
for _lim in (register_limiter, login_limiter, api_limiter):
    _lim.max_requests = 100000

from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
