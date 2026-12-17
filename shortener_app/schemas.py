"""Pydantic v2 request schemas for Linkmark URL Shortener."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LinkCreate(BaseModel):
    target_url: str = Field(..., min_length=1, max_length=2048)
    title: str = Field("", max_length=120)
    custom_alias: str = Field("", max_length=40)
    max_clicks: int | None = Field(None, ge=1)
    expires_at: str | None = None
    password: str | None = Field(None, max_length=128)
    utm_source: str = Field("", max_length=80)
    utm_medium: str = Field("", max_length=80)
    utm_campaign: str = Field("", max_length=80)


class LinkUpdate(BaseModel):
    active: bool | None = None
    title: str | None = Field(None, max_length=120)
    target_url: str | None = Field(None, min_length=1, max_length=2048)


class PreviewUrlRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
