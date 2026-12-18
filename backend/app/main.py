# -*- coding: utf-8 -*-
"""FastAPI 应用入口：注册路由、CORS、初始化数据、托管前端静态文件。
含请求指标中间件、API 限流、深度健康检查与结构化错误响应。"""
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import SessionLocal, init_db
from .logging_setup import setup_logging
from .routers import admin, auth, chat, emotion, fortune, forum, knowledge, payments, points, profile
from .security import hash_password
from .observability import metrics
from .security.rate_limit import api_limiter

setup_logging()
logger = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
UPLOAD_DIR = Path(settings.UPLOAD_DIR)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _seed_admin() -> None:
    from .models import User
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.phone == settings.ADMIN_PHONE).first():
            db.add(User(
                phone=settings.ADMIN_PHONE,
                nickname="管理员",
                password_hash=hash_password(settings.ADMIN_PASSWORD),
                role="admin",
            ))
            db.commit()
            logger.info("已创建初始管理员账号 %s", settings.ADMIN_PHONE)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _seed_admin()
    try:
        yield
    finally:
        from .services import llm_client
        await llm_client.aclose()


# 生产环境关闭自动文档（/docs、/redoc、/openapi.json），
# 避免接口结构暴露给攻击者。开发时用环境变量 DEBUG 控制。
app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# CORS：默认 * 便于本地开发/内网使用；显式配置 CORS_ORIGINS 时按列表放开。
# 携带凭据（Authorization 头）与通配来源不能同时成立，此处按配置自动选择。
_allow_credentials = "*" not in settings.CORS_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# API 限流中间件：单 IP 60秒/200次（防接口批量扫描 DoS）
# 登录/注册有更严的专属限流（auth.py 内），不在本层重复限制
# ============================================================
_SKIP_PREFIXES = ("/api/health", "/uploads", "/assets", "/models")
_SKIP_PATHS = ("/api/auth/login", "/api/auth/register")


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    # 只对 /api 下的业务接口限流；静态资源与健康检查豁免，登录/注册有专属限流
    if (path.startswith("/api")
            and not path.startswith(_SKIP_PREFIXES)
            and path not in _SKIP_PATHS):
        from .security import client_ip
        if not api_limiter.check(client_ip(request)):
            return JSONResponse(
                status_code=429,
                content={"detail": "请求过于频繁，请稍后重试"},
                headers={"Retry-After": "60"},
            )
    return await call_next(request)


# 归一化 URL 用于指标聚合：/api/chat/sessions/123/messages → /api/chat/sessions/{id}/messages
_NUMERIC_SEG = re.compile(r"/\d+(?=/|$)")
_LONG_TOKEN_SEG = re.compile(r"/[0-9a-f]{16,}(?=/|$)")


def _metric_path(path: str) -> str:
    path = _LONG_TOKEN_SEG.sub("/{token}", path)
    path = _NUMERIC_SEG.sub("/{id}", path)
    return path


# ============================================================
# 请求指标中间件：记录每个请求的延迟与状态码
# ============================================================
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.time()
    try:
        response = await call_next(request)
        latency_ms = (time.time() - start) * 1000
        # 记录 API 请求（静态资源性能不重要，不记）
        path = request.url.path
        if path.startswith("/api") and not path.startswith("/api/health"):
            metrics.record_request(_metric_path(path), request.method,
                                   response.status_code, latency_ms)
        return response
    except Exception as exc:
        latency_ms = (time.time() - start) * 1000
        error_detail = f"{type(exc).__name__}: {str(exc)[:200]}"
        metrics.record_request(_metric_path(request.url.path), request.method,
                               500, latency_ms, error_detail)
        # 未处理异常的完整堆栈打到 stderr（docker compose logs 可见），便于定位 500
        logger.exception("未处理异常 %s %s", request.method, request.url.path)
        # 结构化错误：绝不把失败包装成 200
        return JSONResponse(
            status_code=500,
            content={
                "detail": "服务内部错误，请稍后重试",
                "error_type": type(exc).__name__,
                "request_id": f"req_{int(time.time() * 1000)}",
            },
        )


app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(emotion.router)
app.include_router(forum.router)
app.include_router(fortune.router)
app.include_router(knowledge.router)
app.include_router(payments.router)
app.include_router(points.router)
app.include_router(profile.router)
app.include_router(admin.router)

# 头像 / 聊天图片 / 社区媒体 / 角色立绘
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


# ============================================================
# 健康检查：浅层（liveness）+ 深层（readiness）
# ============================================================
@app.get("/api/health")
def health():
    """浅层健康检查：进程存活。K8s/容器探针用。"""
    return {"status": "ok", "app": settings.APP_NAME,
            "llm": settings.LLM_ENABLED, "timestamp": int(time.time())}


def _health_deep_checks(db) -> dict:
    from .observability import llm_breaker
    checks = {}

    # 1. 数据库连接
    try:
        from sqlalchemy import text as _text
        db.execute(_text("SELECT 1"))
        checks["database"] = {"status": "ok", "message": "连接正常"}
    except Exception as e:
        checks["database"] = {"status": "fail", "message": str(e)[:100]}

    # 2. 磁盘空间
    try:
        import shutil
        total, used, free = shutil.disk_usage(Path(__file__).parent)
        free_pct = free / total * 100
        checks["disk"] = {
            "status": "ok" if free_pct > 10 else "warn",
            "message": f"剩余 {free_pct:.0f}%（{free // (1024**3):.1f}GB）",
        }
    except Exception:
        checks["disk"] = {"status": "unknown", "message": "无法检测"}

    # 3. LLM 断路器状态
    breaker = llm_breaker.status()
    checks["llm_circuit"] = {
        "status": ("ok" if breaker["state"] == "closed" else
                   "degraded" if breaker["state"] == "half_open" else "fail"),
        "message": f"断路器 {breaker['state']}，"
                   f"连续失败 {breaker['failure_count']} 次"
                   + (f"，最近错误: {breaker['last_error'][:60]}" if breaker["last_error"] else ""),
    }

    # 4. 最近 5 分钟错误率
    try:
        summary = metrics.request_summary(minutes=5)
        err_rate = summary["error_rate"]
        checks["recent_errors"] = {
            "status": "ok" if err_rate < 5 else "warn" if err_rate < 20 else "fail",
            "message": f"5 分钟 {summary['count']} 次请求，错误率 {err_rate}%"
            if summary["count"] else "5 分钟内无请求",
        }
    except Exception:
        checks["recent_errors"] = {"status": "unknown", "message": "无法检测"}

    return checks


@app.get("/api/health/deep")
def health_deep():
    """深度健康检查：检查依赖可用性。部署就绪探针 / 监控告警用。"""
    db = SessionLocal()
    try:
        checks = _health_deep_checks(db)
    finally:
        db.close()

    all_ok = all(c["status"] == "ok" for c in checks.values())
    any_fail = any(c["status"] == "fail" for c in checks.values())
    overall = "ok" if all_ok else "degraded" if not any_fail else "fail"

    return {
        "status": overall,
        "checks": checks,
        "timestamp": int(time.time()),
    }


# 生产环境可托管前端构建产物（若 dist 存在）
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"),
              name="assets")
    if (FRONTEND_DIST / "models").is_dir():
        app.mount("/models", StaticFiles(directory=FRONTEND_DIST / "models"), name="models")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "接口不存在"})
        # full_path 来自通配路由；拼接前确认不会跳出 dist 目录（防路径遍历读到任意文件）
        target = (FRONTEND_DIST / full_path).resolve()
        if (full_path
                and target.is_relative_to(FRONTEND_DIST)
                and target.is_file()):
            return FileResponse(target)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index)
        return JSONResponse(
            status_code=404,
            content={"detail": "页面不存在", "path": full_path},
        )
