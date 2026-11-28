from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import require_roles
from app.models.models import TallyQueue, Order, User
from app.schemas.schemas import TallyQueueRead
from app.services.tally_service import process_tally_queue_item
from pydantic import BaseModel

router = APIRouter(prefix="/tally", tags=["tally"])

class SyncTriggerRequest(BaseModel):
    queue_id: int
    simulate_failure: bool = False

@router.get("/queue", response_model=List[TallyQueueRead])
def get_tally_queue(
    status: Optional[str] = None,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
):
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
            sync_timestamp=t.sync_timestamp,
            created_at=t.created_at
        ))
    return results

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
        )
        return {
            "success": updated.status == "SYNCED",
            "status": updated.status,
            "attempts": updated.attempts,
            "error": updated.last_error,
            "sync_timestamp": updated.sync_timestamp
        }
    except ValueError as e:
        msg = str(e)
        if "not found" in msg.lower():
            raise HTTPException(status_code=404, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/reconciliation")
def get_tally_reconciliation(
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
):
    base = db.query(TallyQueue).filter(TallyQueue.distributor_id == current_user.distributor_id)
    total = base.count()
    synced = base.filter(TallyQueue.status == "SYNCED").count()
    failed = base.filter(TallyQueue.status == "FAILED").count()
    pending = base.filter(TallyQueue.status == "PENDING").count()

    return {
        "total_queued": total,
        "synced": synced,
        "failed": failed,
        "pending": pending,
        "sync_health_percentage": round((synced / total * 100), 1) if total > 0 else 100.0,
        "endpoint_target": "http://localhost:9000 (Tally XML Broker)",
        "simulation_mode": True
    }
