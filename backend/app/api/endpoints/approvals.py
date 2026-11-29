from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload
from app.core.database import begin_immediate_write, get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import require_roles, verify_pin
from app.models.models import ApprovalRequest, Order, User, Customer, AuditLog, Inventory
from app.schemas.schemas import ApprovalRequestRead, ApprovalActionRequest
from app.services.policy_service import get_or_create_business_rules
from app.services.order_service import lock_tenant_order_writes
from app.services.tally_service import generate_tally_sales_order_xml, enqueue_tally_sync

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=List[ApprovalRequestRead])
def get_approvals(
    response: Response,
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    status: Optional[str] = None,
    include_count: bool = False,
    current_user: User = Depends(require_roles("owner", "accountant")),
    db: Session = Depends(get_db, scope="function"),
):
    query = db.query(ApprovalRequest).options(
        joinedload(ApprovalRequest.order), joinedload(ApprovalRequest.customer), joinedload(ApprovalRequest.requested_by)
    ).filter(
        ApprovalRequest.distributor_id == current_user.distributor_id
    )
    if status:
        query = query.filter(ApprovalRequest.status == status)

    if include_count:
        response.headers["X-Total-Count"] = str(query.count())
    approvals = page_by_id(query, response, ApprovalRequest.id, limit, cursor, descending=True)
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
    db: Session = Depends(get_db, scope="function"),
):
    if req.action not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="Invalid action. Must be APPROVE or REJECT.")

    # Verify acting authenticated Owner's PIN against hashed credential
    if not verify_pin(req.owner_pin, owner.pin_hash):
        raise HTTPException(status_code=401, detail="Invalid Owner Authorization PIN")

    begin_immediate_write(db)
    lock_tenant_order_writes(db, owner.distributor_id)

    approval = db.query(ApprovalRequest).filter(
        ApprovalRequest.id == req.approval_id,
        ApprovalRequest.distributor_id == owner.distributor_id,
    ).with_for_update().first()
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if approval.status != "PENDING":
        raise HTTPException(status_code=400, detail=f"Request already processed ({approval.status})")

    order = db.query(Order).filter(
        Order.id == approval.order_id,
        Order.distributor_id == owner.distributor_id,
    ).with_for_update().first()
    if not order:
        raise HTTPException(status_code=404, detail="Associated order not found")

    if order.status != "PENDING_APPROVAL":
        raise HTTPException(status_code=400, detail=f"Order is not awaiting approval (status: {order.status})")

    # Version-bound optimistic concurrency check
    if approval.order_version != order.version:
        raise HTTPException(status_code=409, detail="Order version mismatch. Order was modified since request.")

    # Policy-snapshot & expiry validation
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    if approval.expires_at and approval.expires_at.replace(tzinfo=None) < now_naive:
        raise HTTPException(status_code=409, detail="Stale approval: authorization window has expired.")
    current_rule = get_or_create_business_rules(db, owner.distributor_id)
    if approval.policy_version is not None and current_rule.version != approval.policy_version and req.action == "APPROVE":
        raise HTTPException(
            status_code=409,
            detail=f"Stale approval snapshot: business policy changed from v{approval.policy_version} to v{current_rule.version}.",
        )

    approval.reviewed_by_id = owner.id
    approval.reviewed_at = datetime.now(timezone.utc)
    approval.owner_notes = req.notes

    if req.action == "APPROVE":
        customer = (
            db.query(Customer)
            .filter(
                Customer.id == order.customer_id,
                Customer.distributor_id == owner.distributor_id,
                Customer.is_active == True,
            )
            .with_for_update()
            .first()
        )
        if not customer:
            raise HTTPException(status_code=404, detail="Associated active customer not found")

        # Pre-approval revalidation: reject stale credit snapshots if risk exposure worsened
        if (
            customer.outstanding_balance > approval.current_outstanding
            or customer.credit_limit < approval.credit_limit
        ):
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=(
                    "Stale approval snapshot: customer credit exposure changed since request "
                    f"(snapshot outstanding ₹{approval.current_outstanding:,.2f}/limit ₹{approval.credit_limit:,.2f} vs "
                    f"current ₹{customer.outstanding_balance:,.2f}/limit ₹{customer.credit_limit:,.2f})."
                ),
            )

        # Pre-approval revalidation: confirm warehouse still covers reserved quantities physically
        req_qty_by_pid = {}
        for it in order.items:
            req_qty_by_pid[it.product_id] = req_qty_by_pid.get(it.product_id, 0) + it.quantity
        for pid, needed_qty in sorted(req_qty_by_pid.items()):
            inv = (
                db.query(Inventory)
                .filter(
                    Inventory.distributor_id == owner.distributor_id,
                    Inventory.product_id == pid,
                    Inventory.warehouse_id == order.warehouse_id,
                )
                .with_for_update()
                .first()
            )
            if not inv or inv.reserved < needed_qty or (inv.on_hand - inv.damaged - inv.blocked) < inv.reserved:
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Stale approval: physical warehouse stock can no longer fulfill reserved order quantity.",
                )

        cas_order = db.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.version == order.version,
                Order.status == "PENDING_APPROVAL",
            )
            .values(status="CONFIRMED", version=Order.version + 1)
        )
        cas_cust = db.execute(
            update(Customer)
            .where(
                Customer.id == customer.id,
                Customer.version == customer.version,
            )
            .values(
                outstanding_balance=Customer.outstanding_balance + order.total_amount,
                version=Customer.version + 1,
            )
        )
        if cas_order.rowcount != 1 or cas_cust.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Concurrent update detected during approval commit.")

        db.expire(order)
        db.expire(customer)
        order = db.query(Order).filter(Order.id == approval.order_id).first()
        customer = db.query(Customer).filter(Customer.id == order.customer_id).first()
        approval.status = "APPROVED"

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
        cas_order = db.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.version == order.version,
                Order.status == "PENDING_APPROVAL",
            )
            .values(status="CANCELLED", version=Order.version + 1)
        )
        if cas_order.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Concurrent order modification during rejection.")
        db.expire(order)
        order = db.query(Order).filter(Order.id == approval.order_id).first()

        # Release reserved inventory atomically (aggregated across duplicate lines)
        rel_qty_by_pid = {}
        for it in order.items:
            rel_qty_by_pid[it.product_id] = rel_qty_by_pid.get(it.product_id, 0) + it.quantity
        for pid, rel_qty in sorted(rel_qty_by_pid.items()):
            inv = (
                db.query(Inventory)
                .filter(
                    Inventory.distributor_id == owner.distributor_id,
                    Inventory.product_id == pid,
                    Inventory.warehouse_id == order.warehouse_id,
                )
                .with_for_update()
                .first()
            )
            if inv:
                db.execute(
                    update(Inventory)
                    .where(Inventory.id == inv.id, Inventory.version == inv.version)
                    .values(reserved=max(0, inv.reserved - rel_qty), version=Inventory.version + 1)
                )
                db.expire(inv)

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
