from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, aliased

from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, bounded_rows
from app.core.security import get_current_user
from app.models.models import Customer, Order, OrderItem, Product, User
from app.schemas.schemas import CustomerRead

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=List[CustomerRead])
def get_customers(
    response: Response,
    search: Optional[str] = Query(None, max_length=150),
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    query = db.query(Customer).filter(
        Customer.distributor_id == current_user.distributor_id,
        Customer.is_active.is_(True),
    )
    if search and (term := search.strip()):
        query = query.filter(or_(
            Customer.name.icontains(term, autoescape=True), Customer.city.icontains(term, autoescape=True),
            Customer.phone.icontains(term, autoescape=True),
        ))
    if cursor is not None:
        anchor = aliased(Customer)
        query = query.join(anchor, and_(anchor.id == cursor, anchor.distributor_id == current_user.distributor_id)).filter(
            or_(Customer.name > anchor.name, and_(Customer.name == anchor.name, Customer.id > anchor.id))
        )
    return bounded_rows(query.order_by(Customer.name, Customer.id), response, limit, lambda row: row.id)


@router.get("/{id}", response_model=CustomerRead)
def get_customer(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    cust = db.query(Customer).filter(
        Customer.id == id,
        Customer.distributor_id == current_user.distributor_id,
    ).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    return cust


@router.get("/{id}/history")
def get_customer_history(id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    did = current_user.distributor_id
    cust = db.query(Customer).filter(
        Customer.id == id,
        Customer.distributor_id == did,
    ).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    active_orders = (
        Order.distributor_id == did, Order.customer_id == id, Order.status != "CANCELLED",
    )
    order_count, total_spend = db.query(func.count(Order.id), func.coalesce(func.sum(Order.total_amount), 0)).filter(
        *active_orders
    ).one()
    recent = db.query(Order.id, Order.order_number, Order.status, Order.total_amount, Order.created_at).filter(
        *active_orders
    ).order_by(Order.id.desc()).limit(5).subquery()
    orders = db.query(recent, func.count(OrderItem.id).label("item_count")).outerjoin(
        OrderItem, OrderItem.order_id == recent.c.id
    ).group_by(*recent.c).order_by(recent.c.id.desc()).all()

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
            Product.distributor_id == did,
        )
        .group_by(Product.id)
        .order_by(func.sum(OrderItem.quantity).desc())
        .limit(8)
        .all()
    )

    return {
        "customer_id": cust.id,
        "customer_name": cust.name,
        "total_orders": order_count,
        "total_spend": float(total_spend),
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
                "item_count": o.item_count,
            }
            for o in orders
        ],
    }
