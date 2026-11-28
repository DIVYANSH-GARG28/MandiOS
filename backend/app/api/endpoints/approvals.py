from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import require_roles, verify_pin
from app.models.models import ApprovalRequest, Order, User, Customer, AuditLog, Inventory
from app.schemas.schemas import ApprovalRequestRead, ApprovalActionRequest
from app.services.tally_service import generate_tally_sales_order_xml, enqueue_tally_sync

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=List[ApprovalRequestRead])
def get_approvals(
    status: Optional[str] = None,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db),
):
    query = db.query(ApprovalRequest).filter(
        ApprovalRequest.distributor_id == current_user.distributor_id
    ).order_by(ApprovalRequest.id.desc())
    if status:
        query = query.filter(ApprovalRequest.status == status)

    approvals = query.all()
    results = []
    for a in approvals:
        results.append(ApprovalRequestRead(
            id=a.id,
            order_id=a.order_id,
            order_number=a.order.order_number if a.order else None,
            customer_id=a.customer_id,
            customer_name=a.customer.name if a.customer else None,
            status=a.status,
            breach_amount=a.breach_amount,
            credit_limit=a.credit_limit,
            current_outstanding=a.current_outstanding,
            order_amount=a.order_amount,
            reason=a.reason,
            order_version=a.order_version,
            owner_notes=a.owner_notes,
            created_at=a.created_at,
            reviewed_at=a.reviewed_at,
            requested_by_name=a.requested_by.full_name if a.requested_by else None
        ))
    return results

@router.post("/action")
def process_approval_action(
    req: ApprovalActionRequest,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    if req.action not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="Invalid action. Must be APPROVE or REJECT.")

    # Verify acting authenticated Owner's PIN against hashed credential
    if not verify_pin(req.owner_pin, owner.pin_hash):
        raise HTTPException(status_code=401, detail="Invalid Owner Authorization PIN")

    approval = db.query(ApprovalRequest).filter(
        ApprovalRequest.id == req.approval_id,
        ApprovalRequest.distributor_id == owner.distributor_id,
    ).first()
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if approval.status != "PENDING":
        raise HTTPException(status_code=400, detail=f"Request already processed ({approval.status})")

    order = db.query(Order).filter(
        Order.id == approval.order_id,
        Order.distributor_id == owner.distributor_id,
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Associated order not found")

    if order.status != "PENDING_APPROVAL":
        raise HTTPException(status_code=400, detail=f"Order is not awaiting approval (status: {order.status})")

    # Version-bound optimistic concurrency check
    if approval.order_version != order.version:
        raise HTTPException(status_code=409, detail="Order version mismatch. Order was modified since request.")

    approval.reviewed_by_id = owner.id
    approval.reviewed_at = datetime.now(timezone.utc)
    approval.owner_notes = req.notes

    if req.action == "APPROVE":
        approval.status = "APPROVED"
        order.status = "CONFIRMED"
        order.version += 1

        # Update customer balance
        customer = db.query(Customer).filter(Customer.id == order.customer_id).first()
        if not customer:
            raise HTTPException(status_code=404, detail="Associated customer not found")
        customer.outstanding_balance += order.total_amount

        # Enqueue Tally XML sync
        items_payload = [
            {
                "product": it.product,
                "quantity": it.quantity,
                "pack_units": it.pack_units,
                "cartons": it.cartons,
                "unit_price": it.unit_price,
                "total_price": it.total_price,
                "gst_amount": it.gst_amount
            }
            for it in order.items
        ]
        tally_xml = generate_tally_sales_order_xml(order, customer, items_payload)
        enqueue_tally_sync(db, order.id, tally_xml, distributor_id=owner.distributor_id)

        db.add(AuditLog(
            distributor_id=owner.distributor_id,
            entity_type="APPROVAL",
            entity_id=approval.id,
            action="CREDIT_BREACH_APPROVED",
            user_id=owner.id,
            details=f"Owner {owner.full_name} approved credit breach for Order {order.order_number}"
        ))
    else:
        approval.status = "REJECTED"
        order.status = "CANCELLED"
        order.version += 1

        # Release reserved inventory
        for it in order.items:
            inv = db.query(Inventory).filter(
                Inventory.distributor_id == owner.distributor_id,
                Inventory.product_id == it.product_id,
                Inventory.warehouse_id == order.warehouse_id
            ).with_for_update().first()
            if inv:
                inv.reserved = max(0, inv.reserved - it.quantity)
                inv.version += 1

        db.add(AuditLog(
            distributor_id=owner.distributor_id,
            entity_type="APPROVAL",
            entity_id=approval.id,
            action="CREDIT_BREACH_REJECTED",
            user_id=owner.id,
            details=f"Owner {owner.full_name} rejected credit breach for Order {order.order_number}"
        ))

    db.commit()
    db.refresh(approval)
    return {"success": True, "status": approval.status, "order_status": order.status}
