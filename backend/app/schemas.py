# -*- coding: utf-8 -*-
"""Pydantic 请求/响应模型。"""
from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    phone: str = Field(min_length=6, max_length=20)
    password: str = Field(min_length=6, max_length=64)
    nickname: str = Field(default="", max_length=50)


class LoginIn(BaseModel):
    phone: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=1, max_length=64)


class TokenOut(BaseModel):
    token: str
    token_type: str = "bearer"
    user_id: int
    nickname: str
    role: str


class SessionCreateIn(BaseModel):
    title: str = Field(default="新的对话", max_length=100)
    persona_id: str = Field(default="nuan", max_length=32)


class MessageIn(BaseModel):
    content: str = Field(default="", max_length=2000)
    msg_type: str = Field(default="text", pattern="^(text|image|voice)$")
    image_url: str = Field(default="", max_length=255)
    model: str | None = Field(default=None, max_length=64)  # 本次使用的 LLM 模型（空=用户偏好/全局默认）


class UserUpdateIn(BaseModel):
    nickname: str | None = None
    password: str | None = None
    is_active: bool | None = None


class ProfileUpdateIn(BaseModel):
    nickname: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, min_length=6, max_length=20)
    avatar: str | None = Field(default=None, max_length=255)
    old_password: str | None = None
    new_password: str | None = Field(default=None, min_length=6, max_length=64)


class SessionRenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class CalibrateIn(BaseModel):
    message_id: int
    emotion_type: str


class PostIn(BaseModel):
    title: str = Field(default="", max_length=120)
    content: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    image_urls: list[str] = Field(default_factory=list, max_length=9)
    blocks: list[dict] = Field(default_factory=list, max_length=30)


class CommentIn(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
