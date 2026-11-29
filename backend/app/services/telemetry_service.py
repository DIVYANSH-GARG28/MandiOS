import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.models.models import AuditLog, IncidentReport, Order, OrderSessionEvent, TallyQueue


VALID_INCIDENT_STATUSES = ("OPEN", "INVESTIGATING", "RESOLVED", "DISMISSED")
VALID_INCIDENT_CATEGORIES = ("WRONG_SKU", "STOCK_MISMATCH", "CREDIT_DISPUTE", "TALLY_SYNC_ERROR", "OCR_ASR_ERROR", "OTHER")
VALID_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def upsert_session_event(
    db: Session,
    *,
    distributor_id: int,
    intake_channel: str = "VOICE_LIVE",
    outcome: Optional[str] = None,
    draft_id: Optional[str] = None,
    session_id: Optional[str] = None,
    order_id: Optional[int] = None,
    routine_eligible_at_intake: Optional[bool] = None,
    clarification_delta: int = 0,
    exception_delta: int = 0,
    processing_duration_ms: Optional[int] = None,
    is_demo: bool = False,
    user_id: Optional[int] = None,
) -> OrderSessionEvent:
    """
    Record or update an OrderSessionEvent row.
    Preserves initial routine_eligible_at_intake once established so failed/aborted
    eligible orders stay in the routine automation denominator.
    """
    ev: Optional[OrderSessionEvent] = None
    if draft_id:
        ev = (
            db.query(OrderSessionEvent)
            .filter(
                OrderSessionEvent.distributor_id == distributor_id,
                OrderSessionEvent.draft_id == draft_id,
            )
            .order_by(OrderSessionEvent.id.desc())
            .first()
        )
    elif order_id:
        ev = (
            db.query(OrderSessionEvent)
            .filter(
                OrderSessionEvent.distributor_id == distributor_id,
                OrderSessionEvent.order_id == order_id,
            )
            .order_by(OrderSessionEvent.id.desc())
            .first()
        )

    if ev is None:
        ev = OrderSessionEvent(
            distributor_id=distributor_id,
            session_id=session_id,
            draft_id=draft_id,
            order_id=order_id,
            intake_channel=intake_channel,
            outcome=outcome or "STARTED",
            routine_eligible_at_intake=True if routine_eligible_at_intake is None else bool(routine_eligible_at_intake),
            clarification_count=max(0, clarification_delta),
            exception_count=max(0, exception_delta),
            processing_duration_ms=processing_duration_ms,
            is_demo=is_demo,
            created_by_id=user_id,
        )
        db.add(ev)
    else:
        if order_id and not ev.order_id:
            ev.order_id = order_id
        if outcome:
            ev.outcome = outcome
        if clarification_delta > 0:
            ev.clarification_count += clarification_delta
        if exception_delta > 0:
            ev.exception_count += exception_delta
        if processing_duration_ms is not None and processing_duration_ms >= 0:
            ev.processing_duration_ms = processing_duration_ms
        if routine_eligible_at_intake is False and ev.outcome == "STARTED":
            ev.routine_eligible_at_intake = False
        if is_demo:
            ev.is_demo = True
        ev.updated_at = _utcnow_naive()

    db.commit()
    db.refresh(ev)
    return ev


def compute_pilot_kpis(
    db: Session,
    distributor_id: int,
    include_demo: bool = False,
) -> Dict[str, Any]:
    """Compute truthful pilot metrics without fabricated baselines or fake denominators."""
    event = OrderSessionEvent
    event_filters = [event.distributor_id == distributor_id]
    if not include_demo:
        event_filters.append(event.is_demo.is_(False))

    eligible = event.routine_eligible_at_intake.is_(True)

    def count_when(predicate):
        return func.count(case((predicate, 1)))

    total_sessions, eligible_total, automated_eligible, failed_eligible, clarification_sessions, exception_sessions, avg_duration = (
        db.query(
            func.count(event.id),
            count_when(eligible),
            count_when(and_(eligible, event.outcome == "COMPLETED_AUTOMATED")),
            count_when(and_(eligible, event.outcome == "FAILED")),
            count_when(or_(event.clarification_count > 0, event.outcome == "CLARIFICATION")),
            count_when(or_(event.exception_count > 0, event.outcome == "PENDING_APPROVAL")),
            func.avg(event.processing_duration_ms),
        ).filter(*event_filters).one()
    )
    channel_breakdown = dict(db.query(event.intake_channel, func.count(event.id)).filter(
        *event_filters
    ).group_by(event.intake_channel).all())

    simulated = or_(
        func.substr(TallyQueue.tally_voucher_guid, 1, 4) == "SIM-",
        func.substr(TallyQueue.last_error, 1, 10) == "SIMULATED_",
    )
    live = case((simulated, False), else_=True).is_(True)
    live_total, live_synced, live_failed, simulated_count = db.query(
        count_when(live),
        count_when(and_(live, TallyQueue.status == "SYNCED")),
        count_when(and_(live, TallyQueue.status.in_(("FAILED", "UNKNOWN_NEEDS_RECONCILIATION")))),
        count_when(simulated),
    ).filter(TallyQueue.distributor_id == distributor_id).one()
    live_evaluated = live_synced + live_failed
    live_tally_sync_rate_pct = round(live_synced / live_evaluated * 100.0, 1) if live_evaluated else 0.0

    open_incidents, resolved_incidents = db.query(
        count_when(IncidentReport.status.in_(("OPEN", "INVESTIGATING"))),
        count_when(IncidentReport.status == "RESOLVED"),
    ).filter(IncidentReport.distributor_id == distributor_id).one()

    return {
        "include_demo": include_demo,
        "total_sessions": total_sessions,
        "routine_eligible_total": eligible_total,
        "routine_automated_count": automated_eligible,
        "failed_eligible_count": failed_eligible,
        "routine_automation_rate_pct": round(automated_eligible / eligible_total * 100.0, 1) if eligible_total else 0.0,
        "eligible_denominator_zero": eligible_total == 0,
        "target_routine_automation_pct": 70.0,
        "target_benchmark_label": "Pilot Target: 70% routine automation (target benchmark, not measured baseline)",
        "clarification_sessions": clarification_sessions,
        "clarification_rate_pct": round(clarification_sessions / total_sessions * 100.0, 1) if total_sessions else 0.0,
        "exception_sessions": exception_sessions,
        "exception_rate_pct": round(exception_sessions / total_sessions * 100.0, 1) if total_sessions else 0.0,
        "avg_processing_ms": round(float(avg_duration), 1) if avg_duration is not None else None,
        "channel_breakdown": channel_breakdown,
        "live_tally_total": live_total,
        "live_tally_evaluated": live_evaluated,
        "live_tally_synced": live_synced,
        "live_tally_failed": live_failed,
        "live_tally_sync_rate_pct": live_tally_sync_rate_pct,
        "simulated_tally_count": simulated_count,
        "open_incidents_count": open_incidents,
        "resolved_incidents_count": resolved_incidents,
    }


def export_pilot_events_csv(db: Session, distributor_id: int, include_demo: bool = False) -> str:
    """Privacy-conscious telemetry export excluding customer names, phones, PINs, or transcripts."""
    q = db.query(OrderSessionEvent).filter(OrderSessionEvent.distributor_id == distributor_id)
    if not include_demo:
        q = q.filter(OrderSessionEvent.is_demo == False)  # noqa: E712
    rows = q.order_by(OrderSessionEvent.id.asc()).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "event_id",
        "intake_channel",
        "outcome",
        "routine_eligible_at_intake",
        "clarification_count",
        "exception_count",
        "processing_duration_ms",
        "is_demo",
        "created_at",
    ])
    for r in rows:
        writer.writerow([
            r.id,
            r.intake_channel,
            r.outcome,
            r.routine_eligible_at_intake,
            r.clarification_count,
            r.exception_count,
            r.processing_duration_ms if r.processing_duration_ms is not None else "",
            r.is_demo,
            r.created_at.isoformat() if r.created_at else "",
        ])
    return buf.getvalue()


def create_incident_report(
    db: Session,
    *,
    distributor_id: int,
    reported_by_id: int,
    title: str,
    description: str,
    category: str = "OTHER",
    severity: str = "MEDIUM",
    order_id: Optional[int] = None,
    session_event_id: Optional[int] = None,
) -> IncidentReport:
    cat = category.strip().upper()
    if cat not in VALID_INCIDENT_CATEGORIES:
        raise ValueError(f"Invalid category. Choose from: {', '.join(VALID_INCIDENT_CATEGORIES)}")
    sev = severity.strip().upper()
    if sev not in VALID_SEVERITIES:
        raise ValueError(f"Invalid severity. Choose from: {', '.join(VALID_SEVERITIES)}")

    if order_id is not None:
        order = db.query(Order).filter(Order.id == order_id, Order.distributor_id == distributor_id).first()
        if not order:
            raise ValueError("Associated order not found in this distributor")

    inc = IncidentReport(
        distributor_id=distributor_id,
        order_id=order_id,
        session_event_id=session_event_id,
        category=cat,
        severity=sev,
        status="OPEN",
        title=title.strip(),
        description=description.strip(),
        reported_by_id=reported_by_id,
    )
    db.add(inc)
    db.flush()
    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="INCIDENT",
            entity_id=inc.id,
            action="INCIDENT_REPORTED",
            user_id=reported_by_id,
            details=f"Reported [{sev}] {cat} incident: {inc.title}",
        )
    )
    db.commit()
    db.refresh(inc)
    return inc


def update_incident_report_status(
    db: Session,
    *,
    distributor_id: int,
    incident_id: int,
    status: str,
    actor_user_id: int,
    resolution_notes: Optional[str] = None,
) -> IncidentReport:
    target_status = status.strip().upper()
    if target_status not in VALID_INCIDENT_STATUSES:
        raise ValueError(f"Invalid incident status. Choose from: {', '.join(VALID_INCIDENT_STATUSES)}")

    inc = (
        db.query(IncidentReport)
        .filter(IncidentReport.id == incident_id, IncidentReport.distributor_id == distributor_id)
        .first()
    )
    if not inc:
        raise ValueError("Incident report not found")

    prev_status = inc.status
    inc.status = target_status
    if resolution_notes is not None:
        inc.resolution_notes = resolution_notes.strip()
    inc.updated_at = _utcnow_naive()
    if target_status in ("RESOLVED", "DISMISSED"):
        inc.resolved_by_id = actor_user_id
        inc.resolved_at = _utcnow_naive()

    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="INCIDENT",
            entity_id=inc.id,
            action=f"INCIDENT_{target_status}",
            user_id=actor_user_id,
            details=f"Incident #{inc.id} transitioned {prev_status} -> {target_status}",
        )
    )
    db.commit()
    db.refresh(inc)
    return inc
