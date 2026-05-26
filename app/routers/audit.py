"""vigil-ia / app/routers/audit.py"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas.api import AuditLogOut
from app.services.repository import repo

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(limit: int = Query(200, ge=1, le=1000)) -> list[AuditLogOut]:
    logs = repo.audit_logs[:limit]
    return [
        AuditLogOut(
            log_uid=log.log_uid,
            user_email=log.user_email,
            action=log.action,
            entity_type=log.entity_type,
            entity_uid=log.entity_uid,
            previous_value=log.previous_value,
            new_value=log.new_value,
            note=log.note,
            created_at=log.created_at,
        )
        for log in logs
    ]
