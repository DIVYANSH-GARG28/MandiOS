from datetime import datetime
from decimal import Decimal
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.models.models import Order, OrderItem, Inventory, Customer, Product, ApprovalRequest, AuditLog, User
from app.services.tally_service import generate_tally_sales_order_xml, enqueue_tally_sync

class OrderService:
    def __init__(self, db: Session):
        self.db = db

    def generate_order_number(self) -> str:
        count = self.db.query(Order).count() + 1
        return f"SO-2026-{count:05d}"

    def create_sales_order(
        self,
        customer_id: int,
        warehouse_id: int,
        items: List[Dict[str, Any]],
        user_id: int,
        voice_transcript: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        force_with_approval: bool = False
    ) -> Order:
        """
        Atomically reserves stock, creates sales order, enqueues Tally sync,
        and logs audit trail.
        """
        # Idempotency check
        if idempotency_key:
            existing = self.db.query(Order).filter(Order.idempotency_key == idempotency_key).first()
            if existing:
                return existing

        customer = self.db.query(Customer).filter(Customer.id == customer_id).first()
        if not customer:
            raise ValueError(f"Customer with ID {customer_id} does not exist.")

        # Compute order financial totals
        subtotal = Decimal("0.00")
        gst_total = Decimal("0.00")
        processed_items = []

        for it in items:
            p_id = it["product_id"]
            qty = int(it["quantity"])
            prod = self.db.query(Product).filter(Product.id == p_id).first()
            if not prod:
                raise ValueError(f"Product {p_id} not found.")

            # Calculate pack units and carton math
            pack_units = it.get("pack_units", "PCS")
            cartons = it.get("cartons")
            if pack_units == "CARTON" and not cartons:
                cartons = qty / prod.pack_size
            elif pack_units == "CARTON" and cartons:
                qty = int(cartons * prod.pack_size)

            unit_price = Decimal(str(it.get("unit_price") or prod.base_price))
            item_total = unit_price * qty
            item_gst = (item_total * prod.gst_rate) / Decimal("100.00")

            subtotal += item_total
            gst_total += item_gst

            processed_items.append({
                "product": prod,
                "quantity": qty,
                "pack_units": pack_units,
                "cartons": cartons,
                "unit_price": unit_price,
                "total_price": item_total,
                "gst_amount": item_gst,
                "notes": it.get("notes")
            })

        total_amount = subtotal + gst_total

        # Credit limit check
        projected_balance = customer.outstanding_balance + total_amount
        requires_approval = projected_balance > customer.credit_limit
        breach_amount = max(Decimal("0.00"), projected_balance - customer.credit_limit)

        order_status = "PENDING_APPROVAL" if (requires_approval and not force_with_approval) else "CONFIRMED"

        # Atomic reservation transaction
        order_num = self.generate_order_number()
        order = Order(
            order_number=order_num,
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            status=order_status,
            order_type="SALES_ORDER",  # Clearly distinct from INVOICE
            subtotal=subtotal,
            gst_amount=gst_total,
            total_amount=total_amount,
            created_by_id=user_id,
            voice_transcript=voice_transcript,
            approval_required=requires_approval,
            approval_reason=f"Credit limit breach of ₹{breach_amount:,.2f}" if requires_approval else None,
            idempotency_key=idempotency_key,
            version=1
        )
        self.db.add(order)
        self.db.flush()

        # Add order items and reserve inventory atomically
        for it in processed_items:
            order_item = OrderItem(
                order_id=order.id,
                product_id=it["product"].id,
                quantity=it["quantity"],
                pack_units=it["pack_units"],
                cartons=it["cartons"],
                unit_price=it["unit_price"],
                total_price=it["total_price"],
                gst_amount=it["gst_amount"],
                notes=it["notes"]
            )
            self.db.add(order_item)

            # Atomic inventory reservation
            inv = self.db.query(Inventory).filter(
                Inventory.product_id == it["product"].id,
                Inventory.warehouse_id == warehouse_id
            ).with_for_update().first()

            if not inv:
                # Create inventory row if doesn't exist
                inv = Inventory(
                    warehouse_id=warehouse_id,
                    product_id=it["product"].id,
                    on_hand=0,
                    reserved=it["quantity"],
                    damaged=0,
                    blocked=0,
                    version=1
                )
                self.db.add(inv)
            else:
                inv.reserved += it["quantity"]
                inv.version += 1

        # If approval required, create version-bound ApprovalRequest
        if requires_approval and not force_with_approval:
            approval = ApprovalRequest(
                order_id=order.id,
                customer_id=customer.id,
                requested_by_id=user_id,
                status="PENDING",
                breach_amount=breach_amount,
                credit_limit=customer.credit_limit,
                current_outstanding=customer.outstanding_balance,
                order_amount=total_amount,
                reason=(
                    f"Order total ₹{total_amount:,.2f} causes outstanding balance to reach "
                    f"₹{projected_balance:,.2f}, breaching credit limit of ₹{customer.credit_limit:,.2f}."
                ),
                order_version=order.version
            )
            self.db.add(approval)
        else:
            # Update customer balance on confirmation
            customer.outstanding_balance += total_amount

            # Enqueue Tally XML sync
            tally_xml = generate_tally_sales_order_xml(order, customer, processed_items)
            enqueue_tally_sync(self.db, order.id, tally_xml)

        # Audit Log
        audit = AuditLog(
            entity_type="ORDER",
            entity_id=order.id,
            action="SALES_ORDER_CREATED",
            user_id=user_id,
            details=f"Order {order.order_number} created with status {order.status}. Total: ₹{total_amount:,.2f}"
        )
        self.db.add(audit)

        self.db.commit()
        self.db.refresh(order)
        return order
