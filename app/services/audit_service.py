from __future__ import annotations

import uuid
from datetime import datetime

from app.models.entities import AuditLog
from app.services.repository import repo


def create_audit_log(
    *,
    user_email: str,
    action: str,
    entity_type: str,
    entity_uid: str,
    previous_value: str | None = None,
    new_value: str | None = None,
    note: str | None = None,
) -> AuditLog:
    log = AuditLog(
        log_uid=f"LOG-{uuid.uuid4().hex[:12].upper()}",
        user_email=user_email,
        action=action,
        entity_type=entity_type,
        entity_uid=entity_uid,
        previous_value=previous_value,
        new_value=new_value,
        note=note,
        created_at=datetime.utcnow(),
    )
    repo.add_audit_log(log)
    return log
