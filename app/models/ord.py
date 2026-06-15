"""ORD advertising creative registry models."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OrdCreative(BaseModel):
    """Advertising creative registered with an ORD provider."""

    id: str
    team_id: str | None = None
    post_id: str | None = None
    erid: str
    provider: str = "mock"
    advertiser_name: str
    advertiser_inn: str
    contract_number: str | None = None
    contract_date: str | None = None
    description: str = ""
    status: str = "registered"
    registered_at: datetime = Field(default_factory=datetime.now)


class OrdRegisterRequest(BaseModel):
    """Request to register a post as an ad creative."""

    post_id: str
    advertiser_name: str
    advertiser_inn: str
    contract_number: str | None = None
    contract_date: str | None = None
