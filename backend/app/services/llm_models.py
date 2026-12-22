# -*- coding: utf-8 -*-
"""LLM 模型池：可用模型的配置、默认模型解析、用户选择校验。

设计：
- llm_models 表由管理后台维护（增删改、额度、启停、默认）；
- 首次启动从仓库中的 JSON 导入模型池配置；实际可调用的模型取决于本机配置的服务商；
- 每次启动按 model_id 增量补齐缺失的种子模型，已有记录（含后台改过的）不会被覆盖；
- 解析优先级：请求显式指定 → 用户偏好 → 全局默认 → 任一启用模型 → 环境变量兜底；
- 未配置任何模型时回落到 settings.LLM_MODEL，保证单模型部署方式仍然可用。
"""
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import BASE_DIR, settings
from ..database import SessionLocal
from ..models import LLMModel

logger = logging.getLogger(__name__)
MODEL_SEED_PATH = BASE_DIR / "seed" / "llm_models.json"
MODEL_SEED_FIELDS = (
    "model_id", "display_name", "description", "enabled",
    "is_default", "free_quota_tokens", "sort_order",
)
_export_lock = Lock()


def export_models() -> int:
    """读取已提交的模型配置，原子替换 JSON 文件。"""
    columns = [getattr(LLMModel, field) for field in MODEL_SEED_FIELDS]
    stmt = select(*columns).order_by(LLMModel.sort_order, LLMModel.id)
    with _export_lock:
        with SessionLocal() as db:
            models = [dict(row) for row in db.execute(stmt).mappings()]
        content = json.dumps(models, ensure_ascii=False, indent=2) + "\n"
        with TemporaryDirectory(dir=MODEL_SEED_PATH.parent) as temp:
            pending = Path(temp) / MODEL_SEED_PATH.name
            pending.write_text(content, encoding="utf-8", newline="\n")
            pending.replace(MODEL_SEED_PATH)
    return len(models)


def sync_model_snapshot() -> dict[str, str]:
    """在数据库提交后导出快照，并让管理后台能提示导出错误。"""
    try:
        export_models()
    except (OSError, SQLAlchemyError):
        logger.exception("模型配置已写入数据库，但 JSON 导出失败")
        return {"snapshot_warning": "数据库已保存，JSON 同步失败。请检查服务日志后重新导出。"}
    return {}


def llm_configured() -> bool:
    """LLM 是否已配置启用（模型列表接口用）。"""
    return bool(settings.LLM_ENABLED and settings.LLM_API_KEY)


def ensure_seed(db: Session) -> None:
    """按 model_id 增量补齐种子模型。

    只插入缺失项，已有记录（包括管理后台改过的额度、启停、默认标记）一律不动，
    因此可以安全地在每次启动时执行，用于给老数据库补充新增模型。
    """
    existing = db.query(LLMModel).all()
    model_ids = {model.model_id for model in existing}
    has_default = any(model.is_default for model in existing)
    seed_models = json.loads(MODEL_SEED_PATH.read_text(encoding="utf-8"))
    additions = []
    for item in seed_models:
        values = {field: item[field] for field in MODEL_SEED_FIELDS}
        if values["model_id"] in model_ids:
            continue
        values["is_default"] = values["is_default"] and not has_default
        has_default = has_default or values["is_default"]
        model_ids.add(values["model_id"])
        additions.append(LLMModel(**values))
    if additions:
        db.add_all(additions)
        db.commit()


def list_enabled(db: Session) -> list[LLMModel]:
    return (db.query(LLMModel)
            .filter(LLMModel.enabled.is_(True))
            .order_by(LLMModel.sort_order, LLMModel.id)
            .all())


def default_model(db: Session) -> LLMModel | None:
    m = (db.query(LLMModel)
         .filter(LLMModel.enabled.is_(True), LLMModel.is_default.is_(True))
         .first())
    if m:
        return m
    return (db.query(LLMModel)
            .filter(LLMModel.enabled.is_(True))
            .order_by(LLMModel.sort_order, LLMModel.id)
            .first())


def resolve_model(db: Session, requested: str | None = None,
                  user_pref: str | None = None) -> str:
    """解析本次调用实际使用的模型 id。"""
    enabled = {m.model_id for m in list_enabled(db)}
    for cand in (requested, user_pref):
        cand = (cand or "").strip()
        if cand and cand in enabled:
            return cand
    d = default_model(db)
    if d:
        return d.model_id
    return settings.LLM_MODEL


def get_enabled(db: Session, model_id: str) -> LLMModel | None:
    return (db.query(LLMModel)
            .filter(LLMModel.model_id == model_id, LLMModel.enabled.is_(True))
            .first())
