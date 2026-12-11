# -*- coding: utf-8 -*-
"""LLM 模型池：可用模型的配置、默认模型解析、用户选择校验。

设计：
- llm_models 表由管理后台维护（增删改、额度、启停、默认）；
- 首次启动自动种子一批阿里云百炼（DashScope OpenAI 兼容接口）上**真实存在**的模型；
  此前种子里的 qwen3.8 / kimi-k3 / glm-5.3 等编号并非百炼提供的模型 ID，用户选中
  会直接调用失败，已移除；需要接入其它模型时在管理后台「模型管理」新增即可；
- 每次启动按 model_id 增量补齐缺失的种子模型，已有记录（含后台改过的）不会被覆盖；
- 解析优先级：请求显式指定 → 用户偏好 → 全局默认 → 任一启用模型 → 环境变量兜底；
- 未配置任何模型时回落到 settings.LLM_MODEL，保证单模型部署方式仍然可用。
"""
from sqlalchemy.orm import Session

from ..config import settings
from ..models import LLMModel

# 种子模型（阿里云百炼；额度为常见新用户免费额度的量级，实际以控制台为准，后台可改）
DEFAULT_MODELS = [
    {"model_id": "qwen-plus", "display_name": "通义千问 Plus",
     "description": "均衡之选：情商与文采兼备，适合深度陪伴",
     "free_quota_tokens": 1_000_000, "is_default": True, "sort_order": 1},
    {"model_id": "qwen-flash", "display_name": "通义千问 Flash",
     "description": "轻快之选：响应最快，适合日常闲聊",
     "free_quota_tokens": 1_000_000, "is_default": False, "sort_order": 2},
    {"model_id": "qwen-max", "display_name": "通义千问 Max",
     "description": "旗舰：中文表达与人设扮演更稳定",
     "free_quota_tokens": 500_000, "is_default": False, "sort_order": 3},
    {"model_id": "qwen-long", "display_name": "通义千问 Long",
     "description": "长文本专家：适合长对话回顾与档案分析",
     "free_quota_tokens": 500_000, "is_default": False, "sort_order": 4},
    {"model_id": "deepseek-v3", "display_name": "DeepSeek V3",
     "description": "深度推理：适合复杂情绪与逻辑分析",
     "free_quota_tokens": 500_000, "is_default": False, "sort_order": 5},
]


def llm_configured() -> bool:
    """LLM 是否已配置启用（模型列表接口用）。"""
    return bool(settings.LLM_ENABLED and settings.LLM_API_KEY)


def ensure_seed(db: Session) -> None:
    """按 model_id 增量补齐种子模型。

    只插入缺失项，已有记录（包括管理后台改过的额度、启停、默认标记）一律不动，
    因此可以安全地在每次启动时执行，用于给老数据库补充新增模型。
    """
    existing = {m.model_id for m in db.query(LLMModel).all()}
    added = False
    for item in DEFAULT_MODELS:
        if item["model_id"] in existing:
            continue
        db.add(LLMModel(**item))
        added = True
    if added:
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
