from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, defer, joinedload

from app.core.config import settings
from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import require_roles
from app.models.models import Order, TallyQueue, User
from app.schemas.schemas import TallyQueueRead
from app.services.tally_service import (
    TallyLeaseConflictError,
    process_tally_queue_item,
    reconcile_unknown_tally_item,
    recover_stale_tally_leases,
    run_due_tally_retries,
)

router = APIRouter(prefix="/tally", tags=["tally"])


class SyncTriggerRequest(BaseModel):
    queue_id: int
    simulate_failure: bool = False


class ReconcileUnknownRequest(BaseModel):
    queue_id: int
    action: str  # MARK_SYNCED_IN_TALLY or RESET_TO_PENDING
    voucher_guid: Optional[str] = None


@router.get("/queue", response_model=List[TallyQueueRead])
def get_tally_queue(
    response: Response,
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    status: Optional[str] = None,
    include_count: bool = False,
    include_xml: bool = True,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    recover_stale_tally_leases(db, distributor_id=current_user.distributor_id)
    query = (
        db.query(TallyQueue).options(joinedload(TallyQueue.order).joinedload(Order.customer))
        .filter(TallyQueue.distributor_id == current_user.distributor_id)
    )
    if not include_xml:
        query = query.options(defer(TallyQueue.tally_xml))
    if status:
        query = query.filter(TallyQueue.status == status)

    if include_count:
        response.headers["X-Total-Count"] = str(query.count())
    items = page_by_id(query, response, TallyQueue.id, limit, cursor, descending=True)
    results = []
    for t in items:
        results.append(TallyQueueRead(
            id=t.id,
            order_id=t.order_id,
            order_number=t.order.order_number if t.order else None,
            customer_name=t.order.customer.name if t.order and t.order.customer else None,
            status=t.status,
            attempts=t.attempts,
            last_error=t.last_error,
            tally_xml=t.tally_xml if include_xml else "",
            next_retry_at=t.next_retry_at,
            tally_voucher_guid=t.tally_voucher_guid,
            sync_timestamp=t.sync_timestamp,
            created_at=t.created_at,
        ))
    return results


@router.get("/queue/{queue_id}/xml")
def download_tally_xml(
    queue_id: int,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    entry = (
        db.query(TallyQueue)
        .filter(TallyQueue.id == queue_id, TallyQueue.distributor_id == current_user.distributor_id)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Tally queue entry not found")
    order_num = entry.order.order_number if entry.order else f"queue-{entry.id}"
    return Response(
        content=entry.tally_xml,
        media_type="application/xml",
        headers={"Content-Disposition": f"attachment; filename={order_num}.xml"},
    )


@router.post("/sync")
def sync_tally_entry(
    req: SyncTriggerRequest,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        updated = process_tally_queue_item(
            db,
            req.queue_id,
            simulate_failure=req.simulate_failure,
            distributor_id=current_user.distributor_id,
            worker_id=f"user-{current_user.id}",
        )
        return {
            "success": updated.status == "SYNCED",
            "status": updated.status,
            "attempts": updated.attempts,
            "error": updated.last_error,
            "next_retry_at": updated.next_retry_at,
            "tally_voucher_guid": updated.tally_voucher_guid,
            "sync_timestamp": updated.sync_timestamp,
        }
    except TallyLeaseConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=400, detail=msg)


@router.post("/reconcile-unknown")
def reconcile_unknown_entry(
    req: ReconcileUnknownRequest,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    try:
        updated = reconcile_unknown_tally_item(
            db,
            entry_id=req.queue_id,
            action=req.action,
            distributor_id=current_user.distributor_id,
            user_id=current_user.id,
            voucher_guid=req.voucher_guid,
        )
        return {"success": True, "status": updated.status, "tally_voucher_guid": updated.tally_voucher_guid}
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=400, detail=msg)


@router.post("/retry-due")
def trigger_due_tally_retries(
    max_items: int = 20,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    return run_due_tally_retries(
        db,
        distributor_id=current_user.distributor_id,
        max_items=max(1, min(100, max_items)),
        worker_id=f"manual-retry-{current_user.id}",
        allow_simulation=True,
    )


@router.get("/reconciliation")
def get_tally_reconciliation(
    response: Response,
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    did = current_user.distributor_id
    counts = dict(db.query(TallyQueue.status, func.count(TallyQueue.id)).filter(
        TallyQueue.distributor_id == did
    ).group_by(TallyQueue.status).all())
    total = sum(counts.values())
    synced = counts.get("SYNCED", 0)

    discrepancy_query = db.query(Order.id, Order.order_number, TallyQueue.status.label("queue_status")).outerjoin(
        TallyQueue, and_(TallyQueue.order_id == Order.id, TallyQueue.distributor_id == did)
    ).filter(
        Order.distributor_id == did, Order.status.in_(("CONFIRMED", "SYNCED")),
        or_(
            TallyQueue.id.is_(None),
            TallyQueue.status == "UNKNOWN_NEEDS_RECONCILIATION",
            and_(Order.status == "SYNCED", TallyQueue.status != "SYNCED"),
        ),
    )
    discrepancies = []
    for row in page_by_id(discrepancy_query, response, Order.id, limit, cursor):
        if row.queue_status is None:
            issue = "MISSING_TALLY_QUEUE_ENTRY"
        elif row.queue_status == "UNKNOWN_NEEDS_RECONCILIATION":
            issue = "AMBIGUOUS_TALLY_POSTING"
        else:
            issue = f"STATUS_MISMATCH_ORDER_SYNCED_QUEUE_{row.queue_status}"
        discrepancies.append({"order_number": row.order_number, "issue": issue})

    return {
        "total_queued": total,
        "synced": synced,
        "failed": counts.get("FAILED", 0),
        "pending": counts.get("PENDING", 0),
        "unknown_needs_reconciliation": counts.get("UNKNOWN_NEEDS_RECONCILIATION", 0),
        "discrepancies": discrepancies,
        "sync_health_percentage": round((synced / total * 100), 1) if total > 0 else 100.0,
        "endpoint_target": f"{settings.TALLY_ENDPOINT} (Tally XML Broker)",
        "simulation_mode": settings.TALLY_SIMULATION_MODE,
        "retry_worker_enabled": not settings.TALLY_SIMULATION_MODE,
        "retry_poll_seconds": settings.TALLY_RETRY_POLL_SECONDS,
        "max_retry_attempts": settings.TALLY_MAX_RETRY_ATTEMPTS,
    }
