from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.models import Order, OrderItem, Customer, Warehouse, User, TallyQueue, AuditLog
from app.schemas.schemas import OrderRead, OrderCreate
from app.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["orders"])

@router.get("", response_model=List[OrderRead])
def get_orders(
    status: Optional[str] = None,
    customer_id: Optional[int] = None,
    warehouse_id: Optional[int] = None,
    db: Session = Depends(get_db)
):
    query = db.query(Order).order_by(Order.id.desc())
    if status:
        query = query.filter(Order.status == status)
    if customer_id:
        query = query.filter(Order.customer_id == customer_id)
    if warehouse_id:
        query = query.filter(Order.warehouse_id == warehouse_id)

    orders = query.all()
    results = []
    for o in orders:
        tally_status = o.tally_entry.status if o.tally_entry else None
        results.append(OrderRead(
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
                    "notes": it.notes
                }
                for it in o.items
            ],
            tally_status=tally_status
        ))
    return results

@router.post("", response_model=OrderRead)
def create_order(
    payload: OrderCreate,
    user_id: int = Query(1),
    db: Session = Depends(get_db)
):
    service = OrderService(db)
    items_data = [item.dict() for item in payload.items]
    try:
        order = service.create_sales_order(
            customer_id=payload.customer_id,
            warehouse_id=payload.warehouse_id,
            items=items_data,
            user_id=user_id,
            voice_transcript=payload.voice_transcript,
            idempotency_key=payload.idempotency_key
        )
        tally_status = order.tally_entry.status if order.tally_entry else None
        return OrderRead(
            id=order.id,
            order_number=order.order_number,
            customer_id=order.customer_id,
            customer_name=order.customer.name,
            warehouse_id=order.warehouse_id,
            warehouse_name=order.warehouse.name,
            status=order.status,
            order_type=order.order_type,
            subtotal=order.subtotal,
            gst_amount=order.gst_amount,
            total_amount=order.total_amount,
            created_by_id=order.created_by_id,
            created_by_name=order.created_by_user.full_name if order.created_by_user else None,
            voice_transcript=order.voice_transcript,
            approval_required=order.approval_required,
            approval_reason=order.approval_reason,
            version=order.version,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=[
                {
                    "id": it.id,
                    "product_id": it.product_id,
                    "product_sku": it.product.sku,
                    "product_name": it.product.model_name,
                    "product_brand": it.product.brand,
                    "quantity": it.quantity,
                    "pack_units": it.pack_units,
                    "cartons": it.cartons,
                    "unit_price": it.unit_price,
                    "total_price": it.total_price,
                    "gst_amount": it.gst_amount,
                    "notes": it.notes
                }
                for it in order.items
            ],
            tally_status=tally_status
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{id}", response_model=OrderRead)
def get_order_by_id(id: int, db: Session = Depends(get_db)):
    o = db.query(Order).filter(Order.id == id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Order not found")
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
                "product_sku": it.product.sku,
                "product_name": it.product.model_name,
                "product_brand": it.product.brand,
                "quantity": it.quantity,
                "pack_units": it.pack_units,
                "cartons": it.cartons,
                "unit_price": it.unit_price,
                "total_price": it.total_price,
                "gst_amount": it.gst_amount,
                "notes": it.notes
            }
            for it in o.items
        ],
        tally_status=tally_status
    )
