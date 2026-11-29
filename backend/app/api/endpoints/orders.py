from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload, selectinload
from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import get_current_user, require_roles
from app.models.models import Customer, Order, OrderDraftRecord, OrderItem, AuditLog, User
from app.schemas.schemas import OrderDraft, OrderRead, OrderCreate, AuditLogRead
from app.services.learning_service import record_verified_alias
from app.services.order_service import ConcurrencyConflictError, IdempotencyConflictError, OrderNotFoundError, OrderService
from app.services.telemetry_service import upsert_session_event

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = None


def _serialize_order(o: Order) -> OrderRead:
    tally_status = o.tally_entry.status if o.tally_entry else None
    return OrderRead(
        id=o.id,
        order_number=o.order_number,
        customer_id=o.customer_id,
        customer_name=o.customer.name if o.customer else None,
        warehouse_id=o.warehouse_id,
        warehouse_name=o.warehouse.name if o.warehouse else None,
        status=o.status,
        order_type=o.order_type,
        subtotal=o.subtotal,
        gst_amount=o.gst_amount,
        total_amount=o.total_amount,
        created_by_id=o.created_by_id,
        created_by_name=o.created_by_user.full_name if o.created_by_user else None,
        voice_transcript=o.voice_transcript,
        approval_required=o.approval_required,
        approval_reason=o.approval_reason,
        version=o.version,
        created_at=o.created_at,
        updated_at=o.updated_at,
        items=[
            {
                "id": it.id,
                "product_id": it.product_id,
                "product_sku": it.product.sku if it.product else None,
                "product_name": it.product.model_name if it.product else None,
                "product_brand": it.product.brand if it.product else None,
                "quantity": it.quantity,
                "pack_units": it.pack_units,
                "cartons": it.cartons,
                "unit_price": it.unit_price,
                "total_price": it.total_price,
                "gst_amount": it.gst_amount,
                "notes": it.notes,
            }
            for it in o.items
        ],
        tally_status=tally_status,
    )


@router.get("", response_model=List[OrderRead])
def get_orders(
    response: Response,
    status: Optional[str] = None,
    customer_id: Optional[int] = None,
    warehouse_id: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=150),
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function")
):
    did = current_user.distributor_id
    query = db.query(Order).options(
        joinedload(Order.customer), joinedload(Order.warehouse), joinedload(Order.created_by_user),
        joinedload(Order.tally_entry), selectinload(Order.items).joinedload(OrderItem.product),
    ).filter(Order.distributor_id == did)
    if status:
        query = query.filter(Order.status == status)
    if customer_id:
        query = query.filter(Order.customer_id == customer_id)
    if warehouse_id:
        query = query.filter(Order.warehouse_id == warehouse_id)

    if search and (term := search.strip()):
        query = query.outerjoin(Customer, and_(Order.customer_id == Customer.id, Customer.distributor_id == did)).filter(
            or_(Order.order_number.icontains(term, autoescape=True), Customer.name.icontains(term, autoescape=True))
        )
    return [_serialize_order(o) for o in page_by_id(query, response, Order.id, limit, cursor, descending=True)]


@router.get("/audit-logs", response_model=List[AuditLogRead])
def get_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    logs = (
        db.query(AuditLog).options(joinedload(AuditLog.user))
        .filter(AuditLog.distributor_id == current_user.distributor_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        AuditLogRead(
            id=log.id,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            action=log.action,
            user_name=log.user.full_name if log.user else "System",
            details=log.details,
            timestamp=log.timestamp,
        )
        for log in logs
    ]


@router.post("", response_model=OrderRead)
def create_order(
    payload: OrderCreate,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function")
):
    draft_rec = None
    if payload.draft_id:
        draft_rec = (
            db.query(OrderDraftRecord)
            .filter(
                OrderDraftRecord.id == payload.draft_id,
                OrderDraftRecord.distributor_id == current_user.distributor_id,
                OrderDraftRecord.user_id == current_user.id,
            )
            .first()
        )
        if draft_rec and draft_rec.status not in ("CONVERTED", "CANCELLED"):
            draft_obj = OrderDraft.model_validate_json(draft_rec.payload_json)
            if any(it.quantity_needs_review for it in draft_obj.items):
                raise HTTPException(
                    status_code=400,
                    detail="Audio-derived quantities require explicit verification before creating an order.",
                )

    service = OrderService(db, distributor_id=current_user.distributor_id)
    items_data = [item.model_dump() for item in payload.items]
    try:
        order = service.create_sales_order(
            customer_id=payload.customer_id,
            warehouse_id=payload.warehouse_id,
            items=items_data,
            user_id=current_user.id,
            voice_transcript=payload.voice_transcript,
            idempotency_key=payload.idempotency_key
        )
        if draft_rec:
            draft_rec.status = "CONVERTED"
            draft_rec.converted_order_id = order.id
            draft_rec.version += 1
            db.commit()
        if payload.learned_aliases:
            for spec in payload.learned_aliases:
                try:
                    record_verified_alias(
                        db,
                        distributor_id=current_user.distributor_id,
                        entity_type=spec.entity_type,
                        entity_id=spec.entity_id,
                        raw_phrase=spec.phrase,
                        user_id=current_user.id,
                        source="CONFIRMED_ORDER",
                        context_customer_id=spec.context_customer_id,
                    )
                except ValueError:
                    pass
        upsert_session_event(
            db,
            distributor_id=current_user.distributor_id,
            intake_channel="VOICE_LIVE" if payload.draft_id else "DIRECT_API",
            outcome="PENDING_APPROVAL" if order.status == "PENDING_APPROVAL" else "COMPLETED_AUTOMATED",
            draft_id=payload.draft_id,
            order_id=order.id,
            routine_eligible_at_intake=(order.status != "PENDING_APPROVAL"),
            exception_delta=1 if order.status == "PENDING_APPROVAL" else 0,
            user_id=current_user.id,
        )
        return _serialize_order(order)
    except (IdempotencyConflictError, ConcurrencyConflictError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{id}", response_model=OrderRead)
def get_order_by_id(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    o = db.query(Order).filter(Order.id == id, Order.distributor_id == current_user.distributor_id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Order not found")
    return _serialize_order(o)


@router.post("/{id}/cancel", response_model=OrderRead)
def cancel_order(
    id: int,
    payload: Optional[OrderCancelRequest] = None,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function")
):
    service = OrderService(db, distributor_id=current_user.distributor_id)
    try:
        order = service.cancel_sales_order(
            order_id=id,
            user_id=current_user.id,
            reason=payload.reason if payload else None,
        )
        upsert_session_event(
            db,
            distributor_id=current_user.distributor_id,
            intake_channel="DIRECT_API",
            outcome="CANCELLED",
            order_id=order.id,
            user_id=current_user.id,
        )
        return _serialize_order(order)
    except OrderNotFoundError:
        raise HTTPException(status_code=404, detail="Order not found")
    except ConcurrencyConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
