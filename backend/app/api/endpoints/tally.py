from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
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
    status: Optional[str] = None,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
):
    recover_stale_tally_leases(db, distributor_id=current_user.distributor_id)
    query = (
        db.query(TallyQueue)
        .filter(TallyQueue.distributor_id == current_user.distributor_id)
        .order_by(TallyQueue.id.desc())
    )
    if status:
        query = query.filter(TallyQueue.status == status)

    items = query.all()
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
            tally_xml=t.tally_xml,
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/reconcile-unknown")
def reconcile_unknown_entry(
    req: ReconcileUnknownRequest,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
):
    did = current_user.distributor_id
    base = db.query(TallyQueue).filter(TallyQueue.distributor_id == did)
    total = base.count()
    synced = base.filter(TallyQueue.status == "SYNCED").count()
    failed = base.filter(TallyQueue.status == "FAILED").count()
    pending = base.filter(TallyQueue.status == "PENDING").count()
    unknown_count = base.filter(TallyQueue.status == "UNKNOWN_NEEDS_RECONCILIATION").count()

    # Check order <-> queue discrepancies
    discrepancies = []
    confirmed_orders = (
        db.query(Order)
        .filter(Order.distributor_id == did, Order.status.in_(["CONFIRMED", "SYNCED"]))
        .all()
    )
    for o in confirmed_orders:
        q = o.tally_entry
        if not q:
            discrepancies.append({"order_number": o.order_number, "issue": "MISSING_TALLY_QUEUE_ENTRY"})
        elif q.status == "UNKNOWN_NEEDS_RECONCILIATION":
            discrepancies.append({"order_number": o.order_number, "issue": "AMBIGUOUS_TALLY_POSTING"})
        elif o.status == "SYNCED" and q.status != "SYNCED":
            discrepancies.append({"order_number": o.order_number, "issue": f"STATUS_MISMATCH_ORDER_SYNCED_QUEUE_{q.status}"})

    return {
        "total_queued": total,
        "synced": synced,
        "failed": failed,
        "pending": pending,
        "unknown_needs_reconciliation": unknown_count,
        "discrepancies": discrepancies,
        "sync_health_percentage": round((synced / total * 100), 1) if total > 0 else 100.0,
        "endpoint_target": f"{settings.TALLY_ENDPOINT} (Tally XML Broker)",
        "simulation_mode": settings.TALLY_SIMULATION_MODE,
        "retry_worker_enabled": not settings.TALLY_SIMULATION_MODE,
        "retry_poll_seconds": settings.TALLY_RETRY_POLL_SECONDS,
        "max_retry_attempts": settings.TALLY_MAX_RETRY_ATTEMPTS,
    }
