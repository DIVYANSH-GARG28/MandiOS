from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import get_current_user, require_roles
from app.models.models import IncidentReport, User
from app.services.telemetry_service import (
    compute_pilot_kpis,
    create_incident_report,
    export_pilot_events_csv,
    update_incident_report_status,
    upsert_session_event,
)

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


class SessionEventRecordRequest(BaseModel):
    intake_channel: str = "VOICE_LIVE"
    outcome: str = "STARTED"
    draft_id: Optional[str] = None
    session_id: Optional[str] = None
    order_id: Optional[int] = None
    routine_eligible_at_intake: bool = True
    clarification_delta: int = 0
    exception_delta: int = 0
    processing_duration_ms: Optional[int] = Field(default=None, ge=0, le=3_600_000)
    is_demo: bool = False


class IncidentCreateRequest(BaseModel):
    order_id: Optional[int] = None
    session_event_id: Optional[int] = None
    category: str = "OTHER"
    severity: str = "MEDIUM"
    title: str = Field(..., min_length=3, max_length=180)
    description: str = Field(..., min_length=3, max_length=2000)


class IncidentStatusUpdateRequest(BaseModel):
    status: str
    resolution_notes: Optional[str] = Field(default=None, max_length=2000)


def _serialize_incident(inc: IncidentReport) -> dict:
    return {
        "id": inc.id,
        "distributor_id": inc.distributor_id,
        "order_id": inc.order_id,
        "session_event_id": inc.session_event_id,
        "category": inc.category,
        "severity": inc.severity,
        "status": inc.status,
        "title": inc.title,
        "description": inc.description,
        "resolution_notes": inc.resolution_notes,
        "reported_by_id": inc.reported_by_id,
        "resolved_by_id": inc.resolved_by_id,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
        "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
    }


@router.get("/kpis")
def get_pilot_kpis(
    include_demo: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    return compute_pilot_kpis(db, distributor_id=current_user.distributor_id, include_demo=include_demo)


@router.post("/events")
def record_session_event_endpoint(
    req: SessionEventRecordRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    ev = upsert_session_event(
        db,
        distributor_id=current_user.distributor_id,
        intake_channel=req.intake_channel,
        outcome=req.outcome,
        draft_id=req.draft_id,
        session_id=req.session_id,
        order_id=req.order_id,
        routine_eligible_at_intake=req.routine_eligible_at_intake,
        clarification_delta=req.clarification_delta,
        exception_delta=req.exception_delta,
        processing_duration_ms=req.processing_duration_ms,
        is_demo=req.is_demo,
        user_id=current_user.id,
    )
    return {
        "id": ev.id,
        "intake_channel": ev.intake_channel,
        "outcome": ev.outcome,
        "routine_eligible_at_intake": ev.routine_eligible_at_intake,
        "is_demo": ev.is_demo,
    }


@router.get("/export")
def export_pilot_telemetry(
    format: str = Query(default="json"),
    include_demo: bool = Query(default=False),
    _user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    fmt = format.strip().lower()
    if fmt == "csv":
        csv_text = export_pilot_events_csv(db, distributor_id=_user.distributor_id, include_demo=include_demo)
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=mandiflow_pilot_telemetry.csv"},
        )
    if fmt == "json":
        return compute_pilot_kpis(db, distributor_id=_user.distributor_id, include_demo=include_demo)
    raise HTTPException(status_code=400, detail="Unsupported export format. Use json or csv.")


@router.get("/incidents")
def list_incidents(
    response: Response,
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    status: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    q = (
        db.query(IncidentReport)
        .filter(IncidentReport.distributor_id == current_user.distributor_id)

    )
    if status:
        q = q.filter(IncidentReport.status == status.strip().upper())
    return [_serialize_incident(inc) for inc in page_by_id(q, response, IncidentReport.id, limit, cursor, descending=True)]


@router.post("/incidents")
def report_incident(
    req: IncidentCreateRequest,
    current_user: User = Depends(require_roles("operator", "owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        inc = create_incident_report(
            db,
            distributor_id=current_user.distributor_id,
            reported_by_id=current_user.id,
            title=req.title,
            description=req.description,
            category=req.category,
            severity=req.severity,
            order_id=req.order_id,
            session_event_id=req.session_event_id,
        )
        return _serialize_incident(inc)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/incidents/{incident_id}")
def update_incident_status(
    incident_id: int,
    req: IncidentStatusUpdateRequest,
    actor: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        inc = update_incident_report_status(
            db,
            distributor_id=actor.distributor_id,
            incident_id=incident_id,
            status=req.status,
            actor_user_id=actor.id,
            resolution_notes=req.resolution_notes,
        )
        return _serialize_incident(inc)
    except ValueError as e:
        raise HTTPException(status_code=404 if "not found" in str(e).lower() else 400, detail=str(e))
