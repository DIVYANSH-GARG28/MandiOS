from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import ApprovalRequest, AuditLog, Customer, Inventory, Order, Product, TallyQueue, User, Warehouse

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats")
def get_dashboard_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    did = current_user.distributor_id
    today = datetime.combine(date.today(), time.min)
    is_today = and_(Order.created_at >= today, Order.created_at < today + timedelta(days=1))
    counts_as_revenue = Order.status.in_(("CONFIRMED", "SYNCED"))
    orders_by_warehouse = {
        row.warehouse_id: row
        for row in db.query(
            Order.warehouse_id,
            func.count().label("total"),
            func.count(case((is_today, 1))).label("today"),
            func.sum(case((counts_as_revenue, Order.total_amount), else_=0)).label("revenue"),
            func.sum(case((and_(is_today, counts_as_revenue), Order.total_amount), else_=0)).label("today_revenue"),
        ).filter(Order.distributor_id == did).group_by(Order.warehouse_id)
    }
    pending_approvals = db.query(func.count(ApprovalRequest.id)).filter(
        ApprovalRequest.distributor_id == did, ApprovalRequest.status == "PENDING"
    ).scalar()
    tally_counts = dict(db.query(TallyQueue.status, func.count(TallyQueue.id)).filter(
        TallyQueue.distributor_id == did, TallyQueue.status.in_(("PENDING", "FAILED"))
    ).group_by(TallyQueue.status).all())

    available = Inventory.on_hand - Inventory.reserved - Inventory.damaged - Inventory.blocked
    product_join = and_(Inventory.product_id == Product.id, Product.distributor_id == did)
    stock_by_warehouse = {
        row.warehouse_id: row
        for row in db.query(
            Inventory.warehouse_id,
            func.sum(available).label("available"),
            func.count(case((available < Product.reorder_level, 1))).label("low_count"),
        ).join(Product, product_join).filter(Inventory.distributor_id == did).group_by(Inventory.warehouse_id)
    }
    low_rows = db.query(Product.brand, Product.model_name, Product.sku, Warehouse.name, available.label("available")).select_from(
        Inventory
    ).join(Product, product_join).join(
        Warehouse, and_(Inventory.warehouse_id == Warehouse.id, Warehouse.distributor_id == did)
    ).filter(Inventory.distributor_id == did, available < Product.reorder_level).order_by(Inventory.id).limit(5).all()
    warehouses = db.query(Warehouse.id, Warehouse.code, Warehouse.name, Warehouse.city).filter(
        Warehouse.distributor_id == did, Warehouse.is_active.is_(True)
    ).order_by(Warehouse.id).all()

    recent_orders = db.query(
        Order.id, Order.order_number, Customer.name.label("customer_name"),
        Warehouse.code.label("warehouse_code"), Order.total_amount, Order.status, Order.created_at
    ).outerjoin(Customer, and_(Order.customer_id == Customer.id, Customer.distributor_id == did)).outerjoin(
        Warehouse, and_(Order.warehouse_id == Warehouse.id, Warehouse.distributor_id == did)
    ).filter(Order.distributor_id == did).order_by(Order.id.desc()).limit(5).all()
    recent_audits = db.query(AuditLog.id, AuditLog.entity_type, AuditLog.action, AuditLog.details, AuditLog.timestamp).filter(
        AuditLog.distributor_id == did
    ).order_by(AuditLog.id.desc()).limit(8).all()

    return {
        "today_orders_count": sum(row.today for row in orders_by_warehouse.values()),
        "total_orders_count": sum(row.total for row in orders_by_warehouse.values()),
        "today_revenue": float(sum(row.today_revenue for row in orders_by_warehouse.values())),
        "total_revenue": float(sum(row.revenue for row in orders_by_warehouse.values())),
        "pending_approvals_count": pending_approvals,
        "pending_tally_count": tally_counts.get("PENDING", 0),
        "failed_tally_count": tally_counts.get("FAILED", 0),
        "low_stock_count": sum(row.low_count for row in stock_by_warehouse.values()),
        "low_stock_items": [
            {
                "product_name": f"{row.brand} {row.model_name}", "sku": row.sku,
                "warehouse": row.name, "available": row.available,
            }
            for row in low_rows
        ],
        "warehouse_stats": [
            {
                "id": wh.id, "code": wh.code, "name": wh.name, "city": wh.city,
                "total_available_units": stock_by_warehouse[wh.id].available if wh.id in stock_by_warehouse else 0,
                "total_orders": orders_by_warehouse[wh.id].total if wh.id in orders_by_warehouse else 0,
            }
            for wh in warehouses
        ],
        "recent_orders": [
            {
                "id": row.id, "order_number": row.order_number, "customer_name": row.customer_name or "N/A",
                "warehouse_code": row.warehouse_code or "N/A", "total_amount": float(row.total_amount),
                "status": row.status, "created_at": row.created_at.strftime("%H:%M, %d %b") if row.created_at else "",
            }
            for row in recent_orders
        ],
        "recent_audits": [
            {
                "id": row.id, "entity_type": row.entity_type, "action": row.action, "details": row.details,
                "timestamp": row.timestamp.strftime("%H:%M:%S") if row.timestamp else "",
            }
            for row in recent_audits
        ],
    }
