from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models.models import Order, OrderItem, Inventory, Customer, Product, Warehouse, ApprovalRequest, AuditLog, User
from app.services.tally_service import generate_tally_sales_order_xml, enqueue_tally_sync

TWO_PLACES = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


class OrderService:
    def __init__(self, db: Session, distributor_id: Optional[int] = None):
        self.db = db
        self.distributor_id = distributor_id

    def generate_order_number(self, distributor_id: int) -> str:
        count = self.db.query(Order).filter(Order.distributor_id == distributor_id).count()
        next_num = count + 1
        while self.db.query(Order).filter(
            Order.distributor_id == distributor_id,
            Order.order_number == f"SO-2026-{next_num:05d}",
        ).first():
            next_num += 1
        return f"SO-2026-{next_num:05d}"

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
        Atomically validates distributor boundaries, stock, reserves inventory,
        creates sales order, enqueues Tally sync (when confirmed), and logs audit trail.
        """
        if not items:
            raise ValueError("Order must contain at least one item.")

        user = self.db.query(User).filter(User.id == user_id, User.is_active == True).first()
        if not user:
            raise ValueError(f"Active user with ID {user_id} does not exist.")

        dist_id = self.distributor_id if self.distributor_id is not None else user.distributor_id
        if user.distributor_id != dist_id:
            raise ValueError("Cross-distributor user reference rejected.")

        # Idempotency check (scoped to distributor)
        if idempotency_key:
            existing = self.db.query(Order).filter(
                Order.distributor_id == dist_id,
                Order.idempotency_key == idempotency_key,
            ).first()
            if existing:
                return existing

        customer = self.db.query(Customer).filter(
            Customer.id == customer_id,
            Customer.distributor_id == dist_id,
            Customer.is_active == True,
        ).first()
        if not customer:
            raise ValueError(f"Customer with ID {customer_id} does not exist in this distributor.")

        warehouse = self.db.query(Warehouse).filter(
            Warehouse.id == warehouse_id,
            Warehouse.distributor_id == dist_id,
            Warehouse.is_active == True,
        ).first()
        if not warehouse:
            raise ValueError(f"Warehouse with ID {warehouse_id} does not exist in this distributor.")

        # Compute order financial totals with strict Decimal pricing
        subtotal = Decimal("0.00")
        gst_total = Decimal("0.00")
        processed_items = []

        for it in items:
            p_id = it["product_id"]
            raw_qty = int(it["quantity"])
            if raw_qty <= 0:
                raise ValueError("Quantity must be greater than zero.")

            prod = self.db.query(Product).filter(
                Product.id == p_id,
                Product.distributor_id == dist_id,
                Product.is_active == True,
            ).first()
            if not prod:
                raise ValueError(f"Product {p_id} not found in this distributor.")

            # Calculate pack units and carton math using SKU-specific pack_size
            pack_units = it.get("pack_units", "PCS")
            raw_cartons = it.get("cartons")
            if pack_units == "CARTON":
                if raw_cartons is not None:
                    cartons = _q2(Decimal(str(raw_cartons)))
                    qty = int(cartons * prod.pack_size)
                else:
                    qty = raw_qty
                    cartons = _q2(Decimal(qty) / Decimal(prod.pack_size))
            else:
                qty = raw_qty
                cartons = _q2(Decimal(str(raw_cartons))) if raw_cartons is not None else None

            if qty <= 0:
                raise ValueError("Resolved piece quantity must be greater than zero.")

            unit_price = _q2(Decimal(str(it.get("unit_price") or prod.base_price)))
            item_total = _q2(unit_price * qty)
            item_gst = _q2((item_total * prod.gst_rate) / Decimal("100.00"))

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

        total_amount = _q2(subtotal + gst_total)

        # Atomic stock check & reservation (never bypass stock validation)
        inventory_updates = []
        for it in processed_items:
            inv = self.db.query(Inventory).filter(
                Inventory.product_id == it["product"].id,
                Inventory.warehouse_id == warehouse_id
            ).with_for_update().first()

            available = inv.available_stock if inv else 0
            if available < it["quantity"]:
                raise ValueError(
                    f"Insufficient available stock for {it['product'].sku} in {warehouse.name}: "
                    f"requested {it['quantity']} pcs, available {available} pcs."
                )
            inventory_updates.append((inv, it["quantity"]))

        # Credit limit check
        projected_balance = customer.outstanding_balance + total_amount
        requires_approval = projected_balance > customer.credit_limit
        breach_amount = max(Decimal("0.00"), projected_balance - customer.credit_limit)

        order_status = "PENDING_APPROVAL" if (requires_approval and not force_with_approval) else "CONFIRMED"

        order_num = self.generate_order_number(dist_id)
        order = Order(
            distributor_id=dist_id,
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

        for it in processed_items:
            self.db.add(OrderItem(
                order_id=order.id,
                product_id=it["product"].id,
                quantity=it["quantity"],
                pack_units=it["pack_units"],
                cartons=it["cartons"],
                unit_price=it["unit_price"],
                total_price=it["total_price"],
                gst_amount=it["gst_amount"],
                notes=it["notes"]
            ))

        for inv, qty in inventory_updates:
            inv.reserved += qty
            inv.version += 1

        # If approval required, create version-bound ApprovalRequest
        if requires_approval and not force_with_approval:
            self.db.add(ApprovalRequest(
                distributor_id=dist_id,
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
            ))
        else:
            # Update customer balance on confirmation
            customer.outstanding_balance += total_amount

            # Enqueue Tally XML sync
            tally_xml = generate_tally_sales_order_xml(order, customer, processed_items)
            enqueue_tally_sync(self.db, order.id, tally_xml, distributor_id=dist_id)

        self.db.add(AuditLog(
            distributor_id=dist_id,
            entity_type="ORDER",
            entity_id=order.id,
            action="SALES_ORDER_CREATED",
            user_id=user_id,
            details=f"Order {order.order_number} created with status {order.status}. Total: ₹{total_amount:,.2f}"
        ))

        self.db.commit()
        self.db.refresh(order)
        return order

    def cancel_sales_order(self, order_id: int, user_id: int, reason: Optional[str] = None) -> Order:
        """Atomically cancel a sales order within distributor boundary."""
        user = self.db.query(User).filter(User.id == user_id, User.is_active == True).first()
        if not user:
            raise ValueError(f"Active user with ID {user_id} does not exist.")
        dist_id = self.distributor_id if self.distributor_id is not None else user.distributor_id

        order = self.db.query(Order).filter(
            Order.id == order_id,
            Order.distributor_id == dist_id,
        ).first()
        if not order:
            raise ValueError(f"Order {order_id} not found.")
        if order.status == "CANCELLED":
            return order
        if order.status == "SYNCED":
            raise ValueError("Cannot cancel an order that has already been synced to Tally.")

        previous_status = order.status
        order.status = "CANCELLED"
        order.version += 1

        for it in order.items:
            inv = self.db.query(Inventory).filter(
                Inventory.distributor_id == dist_id,
                Inventory.product_id == it.product_id,
                Inventory.warehouse_id == order.warehouse_id
            ).with_for_update().first()
            if inv:
                inv.reserved = max(0, inv.reserved - it.quantity)
                inv.version += 1

        if previous_status == "CONFIRMED":
            customer = self.db.query(Customer).filter(
                Customer.id == order.customer_id,
                Customer.distributor_id == dist_id,
            ).first()
            if customer:
                customer.outstanding_balance = max(Decimal("0.00"), customer.outstanding_balance - order.total_amount)

        if order.approval_request and order.approval_request.status == "PENDING":
            order.approval_request.status = "REJECTED"
            order.approval_request.reviewed_by_id = user_id
            order.approval_request.reviewed_at = datetime.now(timezone.utc)
            order.approval_request.owner_notes = reason or "Order cancelled"

        self.db.add(AuditLog(
            distributor_id=dist_id,
            entity_type="ORDER",
            entity_id=order.id,
            action="SALES_ORDER_CANCELLED",
            user_id=user_id,
            details=f"Order {order.order_number} cancelled from {previous_status}. Reason: {reason or 'Operator request'}"
        ))

        self.db.commit()
        self.db.refresh(order)
        return order
