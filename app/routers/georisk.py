from __future__ import annotations

from fastapi import APIRouter, Query

from app.models.entities import RiskLevel
from app.schemas.api import CityRiskSummary, GeoRiskPoint
from app.services.repository import repo

router = APIRouter(prefix="/georisk", tags=["georisk"])


@router.get("/points", response_model=list[GeoRiskPoint])
def georisk_points(
    risk_level: RiskLevel | None = None,
    city: str | None = None,
    limit: int = Query(1000, ge=1, le=5000),
) -> list[GeoRiskPoint]:
    _, alerts = repo.list_alerts(limit=limit, offset=0, risk_level=risk_level, city=city)
    points: list[GeoRiskPoint] = []
    for alert in alerts:
        tx = repo.transactions[alert.transaction_uid]
        points.append(
            GeoRiskPoint(
                alert_uid=alert.alert_uid,
                transaction_uid=tx.transaction_uid,
                risk_score=alert.risk_score,
                risk_level=alert.risk_level.value,
                alert_type=alert.alert_type,
                city=tx.city,
                postal_code=tx.postal_code,
                latitude=tx.latitude,
                longitude=tx.longitude,
                amount=tx.amount,
                transaction_datetime=tx.transaction_datetime,
            )
        )
    return points


@router.get("/cities", response_model=list[CityRiskSummary])
def city_risk_summary() -> list[CityRiskSummary]:
    return [CityRiskSummary(**row) for row in repo.city_risk_summary()]


@router.get("/risk-zones")
def risk_zones_geojson(min_risk_index: float = Query(0, ge=0, le=100)) -> dict:
    """Return a simple GeoJSON layer usable directly in Leaflet/MapLibre.

    In a later PostGIS version, this endpoint can return polygons by postal code,
    census geography or custom risk cells. For MVP 0.1 it returns city centroids.
    """
    features = []
    for row in repo.city_risk_summary():
        if row["risk_index"] < min_risk_index:
            continue
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [row["longitude"], row["latitude"]],
            },
            "properties": row,
        })
    return {"type": "FeatureCollection", "features": features}
