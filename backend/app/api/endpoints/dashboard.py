from decimal import Decimal
from datetime import datetime, date
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import Order, Customer, Inventory, Product, Warehouse, ApprovalRequest, TallyQueue, AuditLog, User

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

@router.get("/stats")
def get_dashboard_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    did = current_user.distributor_id
    # Today's date calculations
    today = date.today()

    # 1. Total Orders & Revenue
    all_orders = db.query(Order).filter(Order.distributor_id == did).all()
    today_orders = [o for o in all_orders if o.created_at and o.created_at.date() == today]
    
    total_revenue = sum(o.total_amount for o in all_orders if o.status in ["CONFIRMED", "SYNCED"])
    today_revenue = sum(o.total_amount for o in today_orders if o.status in ["CONFIRMED", "SYNCED"])

    # 2. Approvals
    pending_approvals = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.distributor_id == did, ApprovalRequest.status == "PENDING")
        .count()
    )

    # 3. Tally Queue
    pending_tally = (
        db.query(TallyQueue)
        .filter(TallyQueue.distributor_id == did, TallyQueue.status == "PENDING")
        .count()
    )
    failed_tally = (
        db.query(TallyQueue)
        .filter(TallyQueue.distributor_id == did, TallyQueue.status == "FAILED")
        .count()
    )

    # 4. Low stock alerts (available < reorder_level)
    inventories = db.query(Inventory).filter(Inventory.distributor_id == did).all()
    low_stock_count = 0
    low_stock_items = []
    for inv in inventories:
        avail = inv.available_stock
        if avail < inv.product.reorder_level:
            low_stock_count += 1
            if len(low_stock_items) < 5:
                low_stock_items.append({
                    "product_name": f"{inv.product.brand} {inv.product.model_name}",
                    "sku": inv.product.sku,
                    "warehouse": inv.warehouse.name,
                    "available": avail,
                    "reorder_level": inv.product.reorder_level
                })

    # 5. Warehouse stock overview
    warehouses = (
        db.query(Warehouse)
        .filter(Warehouse.distributor_id == did, Warehouse.is_active == True)
        .all()
    )
    warehouse_stats = []
    for wh in warehouses:
        wh_invs = (
            db.query(Inventory)
            .filter(Inventory.distributor_id == did, Inventory.warehouse_id == wh.id)
            .all()
        )
        wh_avail = sum(i.available_stock for i in wh_invs)
        wh_orders = (
            db.query(Order)
            .filter(Order.distributor_id == did, Order.warehouse_id == wh.id)
            .count()
        )
        warehouse_stats.append({
            "id": wh.id,
            "code": wh.code,
            "name": wh.name,
            "city": wh.city,
            "total_available_units": wh_avail,
            "total_orders": wh_orders
        })

    # 6. Recent Orders
    recent_orders = (
        db.query(Order)
        .filter(Order.distributor_id == did)
        .order_by(Order.id.desc())
        .limit(5)
        .all()
    )
    recent_orders_list = [
        {
            "id": o.id,
            "order_number": o.order_number,
            "customer_name": o.customer.name if o.customer else "N/A",
            "warehouse_code": o.warehouse.code if o.warehouse else "N/A",
            "total_amount": float(o.total_amount),
            "status": o.status,
            "created_at": o.created_at.strftime("%H:%M, %d %b") if o.created_at else ""
        }
        for o in recent_orders
    ]

    # 7. Recent Audit Logs
    recent_audits = (
        db.query(AuditLog)
        .filter(AuditLog.distributor_id == did)
        .order_by(AuditLog.id.desc())
        .limit(8)
        .all()
    )
    audit_list = [
        {
            "id": a.id,
            "entity_type": a.entity_type,
            "action": a.action,
            "details": a.details,
            "timestamp": a.timestamp.strftime("%H:%M:%S") if a.timestamp else ""
        }
        for a in recent_audits
    ]

    return {
        "today_orders_count": len(today_orders),
        "total_orders_count": len(all_orders),
        "today_revenue": float(today_revenue),
        "total_revenue": float(total_revenue),
        "pending_approvals_count": pending_approvals,
        "pending_tally_count": pending_tally,
        "failed_tally_count": failed_tally,
        "low_stock_count": low_stock_count,
        "low_stock_items": low_stock_items,
        "warehouse_stats": warehouse_stats,
        "recent_orders": recent_orders_list,
        "recent_audits": audit_list
    }
