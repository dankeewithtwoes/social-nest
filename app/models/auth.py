from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class User(BaseModel):
    id: str
    email: str
    name: str
    password_hash: str
    avatar_url: str | None = None
    active: bool = True
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class Session(BaseModel):
    id: str
    user_id: str
    token_hash: str
    created_at: datetime = Field(default_factory=datetime.now)
    expires_at: datetime


class RegisterRequest(BaseModel):
    email: str
    name: str
    password: str = Field(min_length=6)


class LoginRequest(BaseModel):
    email: str
    password: str


class UserPublic(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: str | None = None
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserPublic
