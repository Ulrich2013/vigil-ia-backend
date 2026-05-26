from __future__ import annotations

from fastapi import APIRouter

from app.schemas.api import DashboardSummary
from app.services.repository import repo

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary() -> DashboardSummary:
    return DashboardSummary(**repo.dashboard_summary())
