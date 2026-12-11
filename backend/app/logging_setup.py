# -*- coding: utf-8 -*-
"""日志初始化：统一格式，压低第三方库的噪音日志。"""
import logging
import sys

from .config import settings

_CONFIGURED = False
_QUIET_LOGGERS = ("httpx", "httpcore")


def setup_logging() -> None:
    """配置根 logger（幂等）。uvicorn 自己的访问日志/错误日志不受影响。"""
    global _CONFIGURED
    if _CONFIGURED:
        return
    _CONFIGURED = True
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.LOG_LEVEL, logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
        root.addHandler(handler)
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
