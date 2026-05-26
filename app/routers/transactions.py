from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Query

from app.schemas.api import PaginatedResponse, TransactionOut
from app.services.repository import repo

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=PaginatedResponse)
def list_transactions(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    city: str | None = None,
    transaction_type: str | None = None,
    min_amount: float | None = Query(None, ge=0),
) -> PaginatedResponse:
    total, rows = repo.list_transactions(
        limit=limit,
        offset=offset,
        city=city,
        transaction_type=transaction_type,
        min_amount=min_amount,
    )
    return PaginatedResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[TransactionOut(**asdict(t)).model_dump() for t in rows],
    )


@router.get("/{transaction_uid}", response_model=TransactionOut)
def get_transaction(transaction_uid: str) -> TransactionOut:
    tx = repo.transactions.get(transaction_uid)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction introuvable.")
    return TransactionOut(**asdict(tx))
