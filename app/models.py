"""Pydantic models for request/response validation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Server ──────────────────────────────────────────────────────────────

class ServerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    ip: str = Field(..., min_length=1, max_length=45)
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)
    log_path: str = Field(..., min_length=1, max_length=500)
    file_filter: str = Field(default="", max_length=200)


class ServerUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    ip: Optional[str] = Field(default=None, min_length=1, max_length=45)
    username: Optional[str] = Field(default=None, min_length=1, max_length=100)
    password: Optional[str] = Field(default=None, min_length=1, max_length=200)
    log_path: Optional[str] = Field(default=None, min_length=1, max_length=500)
    file_filter: Optional[str] = Field(default=None, max_length=200)


class ServerResponse(BaseModel):
    id: int
    name: str
    ip: str
    username: str
    password: str
    log_path: str
    file_filter: str
    created_at: str
    updated_at: str


# ── Query ───────────────────────────────────────────────────────────────

class QueryRequest(BaseModel):
    server_ids: list[int]
    preset: Optional[str] = None   # "10m", "30m", "1h"
    start_time: Optional[str] = None  # ISO datetime string for custom range
    end_time: Optional[str] = None
    concurrency: int = Field(default=4, ge=1, le=8)


# ── Download ────────────────────────────────────────────────────────────

class DownloadRequest(BaseModel):
    server_id: int
    file_paths: list[str]   # relative paths from log_path
    start_time: str
    end_time: str