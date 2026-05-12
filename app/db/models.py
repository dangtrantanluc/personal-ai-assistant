from __future__ import annotations

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.types import String
from sqlmodel import Field, SQLModel


class Task(SQLModel, table=True):
    __tablename__ = "task"

    id: int | None = Field(default=None, primary_key=True)
    title: str
    description: str | None = None
    status: str = Field(default="todo")
    priority: str = Field(default="med")
    deadline: datetime | None = None
    completed_at: datetime | None = None
    project: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Note(SQLModel, table=True):
    __tablename__ = "note"

    id: int | None = Field(default=None, primary_key=True)
    task_id: int | None = Field(default=None, foreign_key="task.id")
    content: str
    created_at: datetime | None = None


class Reminder(SQLModel, table=True):
    __tablename__ = "reminder"

    id: int | None = Field(default=None, primary_key=True)
    task_id: int | None = Field(default=None, foreign_key="task.id")
    fire_at: datetime
    fired_at: datetime | None = None
    message: str | None = None
    created_at: datetime | None = None


class AuditLog(SQLModel, table=True):
    __tablename__ = "audit_log"

    id: int | None = Field(default=None, primary_key=True)
    tool: str
    args_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB))
    result_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB))
    error_message: str | None = None
    duration_ms: int | None = None
    correlation_id: str | None = None
    source: str | None = None
    created_at: datetime | None = None


class Memory(SQLModel, table=True):
    __tablename__ = "memory"

    id: int | None = Field(default=None, primary_key=True)
    conversation_id: str | None = None
    user_text: str
    reply_text: str
    summary: str
    embedding: list[float] | None = Field(default=None, sa_column=Column(Vector(384)))
    tools_used: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB))
    project_tags: list[str] | None = Field(default=None, sa_column=Column(ARRAY(String)))
    correlation_id: str | None = None
    created_at: datetime | None = None


class GoogleCreds(SQLModel, table=True):
    __tablename__ = "google_creds"

    id: int = Field(default=1, primary_key=True)
    refresh_token: str
    access_token: str | None = None
    token_expiry: datetime | None = None
    email: str | None = None
    scopes: list[str] | None = Field(default=None, sa_column=Column(ARRAY(String)))
    created_at: datetime | None = None
    updated_at: datetime | None = None
