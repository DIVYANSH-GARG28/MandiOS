import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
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
    q = db.query(OrderSessionEvent).filter(OrderSessionEvent.distributor_id == distributor_id)
    if not include_demo:
        q = q.filter(OrderSessionEvent.is_demo == False)  # noqa: E712
    events = q.all()

    total_sessions = len(events)
    eligible_events = [e for e in events if e.routine_eligible_at_intake]
    eligible_total = len(eligible_events)
    automated_eligible = sum(1 for e in eligible_events if e.outcome == "COMPLETED_AUTOMATED")
    failed_eligible = sum(1 for e in eligible_events if e.outcome == "FAILED")

    routine_automation_rate_pct = (
        round((automated_eligible / eligible_total) * 100.0, 1) if eligible_total > 0 else 0.0
    )

    clarification_sessions = sum(1 for e in events if e.clarification_count > 0 or e.outcome == "CLARIFICATION")
    exception_sessions = sum(1 for e in events if e.exception_count > 0 or e.outcome == "PENDING_APPROVAL")
    clarification_rate_pct = (
        round((clarification_sessions / total_sessions) * 100.0, 1) if total_sessions > 0 else 0.0
    )
    exception_rate_pct = (
        round((exception_sessions / total_sessions) * 100.0, 1) if total_sessions > 0 else 0.0
    )

    durations = [e.processing_duration_ms for e in events if e.processing_duration_ms is not None]
    avg_processing_ms = round(sum(durations) / len(durations), 1) if durations else None

    channel_breakdown: Dict[str, int] = {}
    for e in events:
        channel_breakdown[e.intake_channel] = channel_breakdown.get(e.intake_channel, 0) + 1

    # Tally metrics: strictly separate simulated entries from live Tally syncs
    tally_rows = db.query(TallyQueue).filter(TallyQueue.distributor_id == distributor_id).all()
    simulated_rows = []
    live_rows = []
    for row in tally_rows:
        is_sim = bool(
            (row.tally_voucher_guid and row.tally_voucher_guid.startswith("SIM-"))
            or (row.last_error and row.last_error.startswith("SIMULATED_"))
        )
        if is_sim:
            simulated_rows.append(row)
        else:
            live_rows.append(row)

    live_synced = sum(1 for r in live_rows if r.status == "SYNCED")
    live_failed = sum(1 for r in live_rows if r.status in ("FAILED", "UNKNOWN_NEEDS_RECONCILIATION"))
    live_evaluated = live_synced + live_failed
    live_tally_sync_rate_pct = round((live_synced / live_evaluated) * 100.0, 1) if live_evaluated > 0 else 0.0

    incidents = db.query(IncidentReport).filter(IncidentReport.distributor_id == distributor_id).all()
    open_incidents = sum(1 for inc in incidents if inc.status in ("OPEN", "INVESTIGATING"))
    resolved_incidents = sum(1 for inc in incidents if inc.status == "RESOLVED")

    return {
        "include_demo": include_demo,
        "total_sessions": total_sessions,
        "routine_eligible_total": eligible_total,
        "routine_automated_count": automated_eligible,
        "failed_eligible_count": failed_eligible,
        "routine_automation_rate_pct": routine_automation_rate_pct,
        "eligible_denominator_zero": eligible_total == 0,
        "target_routine_automation_pct": 70.0,
        "target_benchmark_label": "Pilot Target: 70% routine automation (target benchmark, not measured baseline)",
        "clarification_sessions": clarification_sessions,
        "clarification_rate_pct": clarification_rate_pct,
        "exception_sessions": exception_sessions,
        "exception_rate_pct": exception_rate_pct,
        "avg_processing_ms": avg_processing_ms,
        "channel_breakdown": channel_breakdown,
        "live_tally_total": len(live_rows),
        "live_tally_evaluated": live_evaluated,
        "live_tally_synced": live_synced,
        "live_tally_failed": live_failed,
        "live_tally_sync_rate_pct": live_tally_sync_rate_pct,
        "simulated_tally_count": len(simulated_rows),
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
