from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import Customer, Order, OrderItem, Product, User
from app.schemas.schemas import CustomerRead

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=List[CustomerRead])
def get_customers(search: Optional[str] = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Customer).filter(
        Customer.distributor_id == current_user.distributor_id,
        Customer.is_active == True,
    )
    if search:
        query = query.filter(Customer.name.ilike(f"%{search}%"))
    return query.order_by(Customer.name.asc()).all()


@router.get("/{id}", response_model=CustomerRead)
def get_customer(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cust = db.query(Customer).filter(
        Customer.id == id,
        Customer.distributor_id == current_user.distributor_id,
    ).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    return cust


@router.get("/{id}/history")
def get_customer_history(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    did = current_user.distributor_id
    cust = db.query(Customer).filter(
        Customer.id == id,
        Customer.distributor_id == did,
    ).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    orders = (
        db.query(Order)
        .filter(
            Order.distributor_id == did,
            Order.customer_id == id,
            Order.status != "CANCELLED",
        )
        .order_by(Order.id.desc())
        .all()
    )

    top_rows = (
        db.query(
            Product.id,
            Product.sku,
            Product.brand,
            Product.model_name,
            Product.category,
            Product.wattage,
            Product.color_cct,
            Product.base_price,
            func.sum(OrderItem.quantity).label("total_qty"),
            func.count(Order.id).label("order_count"),
            func.max(Order.created_at).label("last_ordered_at"),
        )
        .join(OrderItem, OrderItem.product_id == Product.id)
        .join(Order, OrderItem.order_id == Order.id)
        .filter(
            Order.distributor_id == did,
            Order.customer_id == id,
            Order.status != "CANCELLED",
        )
        .group_by(Product.id)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(8)
        .all()
    )

    return {
        "customer_id": cust.id,
        "customer_name": cust.name,
        "total_orders": len(orders),
        "total_spend": float(sum(o.total_amount for o in orders)),
        "frequent_skus": [
            {
                "product_id": r.id,
                "sku": r.sku,
                "brand": r.brand,
                "model_name": r.model_name,
                "category": r.category,
                "wattage": r.wattage,
                "color_cct": r.color_cct,
                "base_price": float(r.base_price),
                "total_qty": int(r.total_qty or 0),
                "order_count": int(r.order_count or 0),
                "last_ordered_at": r.last_ordered_at.isoformat() if r.last_ordered_at else None,
            }
            for r in top_rows
        ],
        "recent_orders": [
            {
                "id": o.id,
                "order_number": o.order_number,
                "status": o.status,
                "total_amount": float(o.total_amount),
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "item_count": len(o.items),
            }
            for o in orders[:5]
        ],
    }
