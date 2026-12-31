# -*- coding: utf-8 -*-
"""配置中心：读取环境变量与 .env 文件（零第三方依赖）。"""
import logging
import os
import secrets
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """极简 .env 解析，仅支持 KEY=VALUE 与 # 注释。"""
    if not path.exists():
        return
    # utf-8-sig：容忍带 BOM 的 .env（否则首个 key 会带上 \\ufeff 而读不到）
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):]
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
_load_dotenv(BASE_DIR / ".env")
_load_dotenv(BASE_DIR.parent / ".env")

# 仓库里公开的开发默认值：只允许在 DEBUG 模式下使用
_DEV_JWT_SECRET = "dev-secret-change-me-9f8a7b6c5d4e3f2a1b0c"
_DEV_ADMIN_PASSWORD = "admin123"


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip() or default)
    except ValueError:
        return default


def _jwt_secret(debug: bool) -> str:
    """解析 JWT 签名密钥。

    密钥决定谁能伪造登录态（包括管理员）。非 DEBUG 模式下若仍在用仓库里公开的
    开发默认值，等于任何人都能签发管理员 token——此时改为生成随机密钥并持久化到
    数据目录（重启后仍有效，用户不必每次重新登录）。
    """
    explicit = os.getenv("JWT_SECRET", "").strip()
    if explicit:
        return explicit
    if debug:
        return _DEV_JWT_SECRET

    secret_file = BASE_DIR / "data" / ".jwt_secret"
    try:
        try:
            saved = secret_file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            saved = ""
        if saved:
            return saved
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        # O_EXCL + 原子落盘：多进程同时启动时不会互相覆盖
        try:
            fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(generated)
            return generated
        except FileExistsError:
            return secret_file.read_text(encoding="utf-8").strip() or generated
    except OSError as e:
        logging.getLogger(__name__).warning(
            "JWT_SECRET 未配置且无法写入 %s（%s），本次启动使用临时随机密钥，重启后所有登录态失效",
            secret_file, e)
        return secrets.token_hex(32)


class Settings:
    # --- 服务 ---
    APP_NAME = os.getenv("APP_NAME", "情绪感知聊天治愈助手")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = _int("PORT", 8000)
    DEBUG = _bool("DEBUG", True)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "").strip().upper() or ("DEBUG" if DEBUG else "INFO")

    # --- 展示时区：库内一律存 UTC，「今天 / 按天统计 / 时段」按该时区切分 ---
    DISPLAY_TIMEZONE = os.getenv("DISPLAY_TIMEZONE", "Asia/Shanghai").strip() or "Asia/Shanghai"

    # --- 数据库（优先 DATABASE_URL=PostgreSQL；缺省回落 DB_PATH=SQLite）---
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
    DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "data" / "healing.db"))

    # --- 上传目录（头像 / 聊天图片 / 社区媒体；测试用环境变量指到临时目录）---
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", "").strip() or str(BASE_DIR / "uploads")

    # --- 跨域：逗号分隔的来源列表；* 表示任意来源（此时不携带凭据）---
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

    # --- 反向代理：置 true 时信任 X-Forwarded-For / X-Forwarded-Proto ---
    # 注意：Docker 端口映射会让容器看到的客户端 IP 都是网关地址，不开的话全站共享一个限流桶。
    TRUST_PROXY_HEADERS = _bool("TRUST_PROXY_HEADERS", True)

    # --- 认证 ---
    JWT_SECRET = _jwt_secret(DEBUG)
    JWT_ALG = "HS256"
    TOKEN_EXPIRE_MINUTES = _int("TOKEN_EXPIRE_MINUTES", 1440)

    # --- 大模型(可选，配置后开启深度情绪分析) ---
    LLM_ENABLED = _bool("LLM_ENABLED", False)
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
    LLM_TIMEOUT = _int("LLM_TIMEOUT", 30)

    # --- 管理平台初始管理员(首次启动自动创建) ---
    ADMIN_PHONE = os.getenv("ADMIN_PHONE", "13800000000")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", _DEV_ADMIN_PASSWORD)

    # --- 积分充值：true = 演示模式（确认即到账）；false = 关闭模拟支付 ---
    PAYMENT_DEMO = _bool("PAYMENT_DEMO", True)

    # --- 全角色行为与示范可单独收窄范围，跨会话记忆仍只开放试点 ---
    DIALOG_POLICY_ENABLED = _bool("DIALOG_POLICY_ENABLED", True)
    DIALOGUE_ENGINE_V3 = _bool("DIALOGUE_ENGINE_V3", True)
    RESPONSE_FOCUS_ENABLED = _bool("RESPONSE_FOCUS_ENABLED", True)
    TURN_PLAN_ENABLED = _bool("TURN_PLAN_ENABLED", True)
    ROLE_FOCUS_ALL_ENABLED = _bool("ROLE_FOCUS_ALL_ENABLED", True)
    ROLE_ATTENTION_ENABLED = _bool("ROLE_ATTENTION_ENABLED", True)
    REPLY_GROUNDING_ENABLED = _bool("REPLY_GROUNDING_ENABLED", False)
    ROLE_CARDS_ENABLED = _bool("ROLE_CARDS_ENABLED", True)
    DIALOG_POLICY_PERSONAS = [
        item.strip() for item in os.getenv("DIALOG_POLICY_PERSONAS", "*").split(",")
        if item.strip()
    ]
    ROLE_PREFERENCES_ENABLED = _bool("ROLE_PREFERENCES_ENABLED", True)
    PERSONA_MEMORY_READ_ENABLED = _bool("PERSONA_MEMORY_READ_ENABLED", True)
    PERSONA_MEMORY_WRITE_ENABLED = _bool("PERSONA_MEMORY_WRITE_ENABLED", True)
    PERSONA_MEMORY_PERSONAS = [
        item.strip() for item in os.getenv("PERSONA_MEMORY_PERSONAS", "yui,nuan").split(",")
        if item.strip()
    ]
    PERSONA_DEMO_ENABLED = _bool("PERSONA_DEMO_ENABLED", True)
    PERSONA_DEMO_PERSONAS = [
        item.strip() for item in os.getenv("PERSONA_DEMO_PERSONAS", "*").split(",")
        if item.strip()
    ]


    def persona_enabled(self, persona_id: str, names: list[str]) -> bool:
        return "*" in names or persona_id in names


settings = Settings()
