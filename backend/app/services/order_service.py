import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, Any, List, Optional
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.database import begin_immediate_write
from app.models.models import (
    Order,
    OrderItem,
    Inventory,
    Customer,
    Product,
    Warehouse,
    ApprovalRequest,
    AuditLog,
    Distributor,
    User,
)
from app.services.policy_service import evaluate_order_risk
from app.services.tally_service import generate_tally_sales_order_xml, enqueue_tally_sync

TWO_PLACES = Decimal("0.01")
MAX_ITEM_QTY = 1_000_000
MAX_CARTONS = Decimal("50000")


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with different payload parameters."""


class OrderNotFoundError(LookupError):
    """Raised when an order does not exist within the authenticated distributor scope."""


class ConcurrencyConflictError(ValueError):
    """Raised when optimistic CAS concurrency checks detect a competing modification."""


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _compute_payload_hash(
    dist_id: int,
    customer_id: int,
    warehouse_id: int,
    processed_items: List[Dict[str, Any]],
) -> str:
    canonical_items = sorted(
        [
            {
                "product_id": it["product"].id,
                "quantity": it["quantity"],
                "pack_units": it["pack_units"],
                "cartons": str(it["cartons"]) if it["cartons"] is not None else None,
            }
            for it in processed_items
        ],
        key=lambda x: (x["product_id"], x["pack_units"], x["quantity"]),
    )
    payload = {
        "distributor_id": dist_id,
        "customer_id": customer_id,
        "warehouse_id": warehouse_id,
        "items": canonical_items,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def lock_tenant_order_writes(db: Session, distributor_id: int) -> None:
    if db.get_bind().dialect.name == "postgresql":
        # Create, approve and cancel share a lock order before touching stock,
        # customer credit or the per-tenant number. Other tenants can proceed.
        db.query(Distributor.id).filter(Distributor.id == distributor_id).with_for_update(key_share=True).one()


class OrderService:
    def __init__(self, db: Session, distributor_id: Optional[int] = None):
        self.db = db
        self.distributor_id = distributor_id

    def generate_order_number(self, distributor_id: int) -> str:
        while True:
            next_num = self.db.execute(
                update(Distributor).where(Distributor.id == distributor_id)
                .values(next_order_number=Distributor.next_order_number + 1)
                .returning(Distributor.next_order_number)
            ).scalar_one() - 1
            order_number = f"SO-2026-{next_num:05d}"
            # Demo seed and historical imports can insert explicit numbers.
            if not self.db.query(Order.id).filter(
                Order.distributor_id == distributor_id, Order.order_number == order_number,
            ).first():
                return order_number

    def create_sales_order(
        self,
        customer_id: int,
        warehouse_id: int,
        items: List[Dict[str, Any]],
        user_id: int,
        voice_transcript: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        force_with_approval: bool = False,
    ) -> Order:
        """
        Atomically acquires write serialization, validates distributor boundaries,
        recomputes server-authoritative pricing & taxes, aggregates duplicate SKUs
        per warehouse, enforces stock & credit invariants with CAS updates, creates
        the sales order + outbox entry, and records an audit event.
        """
        if not items:
            raise ValueError("Order must contain at least one item.")

        try:
            begin_immediate_write(self.db)

            user = self.db.query(User).filter(User.id == user_id, User.is_active == True).first()
            if not user:
                raise ValueError(f"Active user with ID {user_id} does not exist.")

            dist_id = self.distributor_id if self.distributor_id is not None else user.distributor_id
            if user.distributor_id != dist_id:
                raise ValueError("Cross-distributor user reference rejected.")
            lock_tenant_order_writes(self.db, dist_id)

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

            # Resolve products & compute server-authoritative financial totals (ignore client prices)
            subtotal = Decimal("0.00")
            gst_total = Decimal("0.00")
            processed_items: List[Dict[str, Any]] = []
            products = {
                product.id: product
                for product in self.db.query(Product).filter(
                    Product.id.in_({item["product_id"] for item in items}),
                    Product.distributor_id == dist_id,
                    Product.is_active.is_(True),
                )
            }

            for it in items:
                p_id = it["product_id"]
                try:
                    raw_qty = int(it["quantity"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("Item quantity must be an integer.") from exc

                if raw_qty <= 0 or raw_qty > MAX_ITEM_QTY:
                    raise ValueError(f"Quantity must be between 1 and {MAX_ITEM_QTY}.")

                prod = products.get(p_id)
                if not prod:
                    raise ValueError(f"Product {p_id} not found in this distributor.")

                pack_units = str(it.get("pack_units") or "PCS").strip().upper()
                if pack_units not in ("PCS", "CARTON"):
                    raise ValueError(f"Invalid pack_units '{pack_units}'. Must be PCS or CARTON.")

                raw_cartons = it.get("cartons")
                if pack_units == "CARTON":
                    if raw_cartons is not None:
                        try:
                            cartons = _q2(Decimal(str(raw_cartons)))
                        except (InvalidOperation, ValueError) as exc:
                            raise ValueError("Invalid carton quantity.") from exc
                        if cartons <= 0 or cartons > MAX_CARTONS:
                            raise ValueError(f"Cartons must be between 0 and {MAX_CARTONS}.")
                        qty = int((cartons * Decimal(prod.pack_size)).to_integral_value(rounding=ROUND_HALF_UP))
                    else:
                        qty = raw_qty
                        cartons = _q2(Decimal(qty) / Decimal(prod.pack_size))
                else:
                    qty = raw_qty
                    if raw_cartons is not None:
                        try:
                            cartons = _q2(Decimal(str(raw_cartons)))
                        except (InvalidOperation, ValueError) as exc:
                            raise ValueError("Invalid carton value.") from exc
                        if cartons <= 0 or cartons > MAX_CARTONS:
                            raise ValueError(f"Cartons must be between 0 and {MAX_CARTONS}.")
                    else:
                        cartons = None

                if qty <= 0 or qty > MAX_ITEM_QTY:
                    raise ValueError(f"Resolved piece quantity must be between 1 and {MAX_ITEM_QTY}.")

                # Server-authoritative unit price & tax strictly from DB Product master
                unit_price = _q2(Decimal(str(prod.base_price)))
                if unit_price <= Decimal("0.00"):
                    raise ValueError(f"Product {prod.sku} has invalid base price.")
                gst_rate = Decimal(str(prod.gst_rate))
                if gst_rate < Decimal("0.00") or gst_rate > Decimal("100.00"):
                    raise ValueError(f"Product {prod.sku} has invalid GST rate.")

                item_total = _q2(unit_price * Decimal(qty))
                item_gst = _q2((item_total * gst_rate) / Decimal("100.00"))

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
                    "notes": it.get("notes"),
                })

            subtotal = _q2(subtotal)
            gst_total = _q2(gst_total)
            total_amount = _q2(subtotal + gst_total)
            payload_hash = _compute_payload_hash(dist_id, customer_id, warehouse_id, processed_items)

            # Payload-fingerprinted idempotency check (scoped to distributor)
            if idempotency_key:
                existing = self.db.query(Order).filter(
                    Order.distributor_id == dist_id,
                    Order.idempotency_key == idempotency_key,
                ).first()
                if existing:
                    if existing.payload_hash and existing.payload_hash != payload_hash:
                        raise IdempotencyConflictError(
                            f"Idempotency key '{idempotency_key}' was already used with a different payload."
                        )
                    self.db.rollback()
                    return existing

            # Aggregate duplicate (product_id, warehouse_id) lines before validating & reserving stock
            aggregated_by_product: Dict[int, tuple[Product, int]] = {}
            for it in processed_items:
                pid = it["product"].id
                prev_prod, prev_qty = aggregated_by_product.get(pid, (it["product"], 0))
                aggregated_by_product[pid] = (prev_prod, prev_qty + it["quantity"])

            # Deterministic lock/check ordering by product_id prevents deadlocks
            locked_inventories: List[Inventory] = []
            for pid in sorted(aggregated_by_product.keys()):
                prod, total_qty = aggregated_by_product[pid]
                inv = (
                    self.db.query(Inventory)
                    .filter(
                        Inventory.distributor_id == dist_id,
                        Inventory.product_id == pid,
                        Inventory.warehouse_id == warehouse_id,
                    )
                    .with_for_update()
                    .first()
                )
                available = inv.available_stock if inv else 0
                if not inv or available < total_qty:
                    raise ValueError(
                        f"Insufficient available stock for {prod.sku} in {warehouse.name}: "
                        f"requested {total_qty} pcs, available {available} pcs."
                    )
                locked_inventories.append(inv)

                cas_inv = self.db.execute(
                    update(Inventory)
                    .where(
                        Inventory.id == inv.id,
                        Inventory.distributor_id == dist_id,
                        Inventory.version == inv.version,
                        (Inventory.on_hand - Inventory.reserved - Inventory.damaged - Inventory.blocked) >= total_qty,
                    )
                    .values(
                        reserved=Inventory.reserved + total_qty,
                        version=Inventory.version + 1,
                    )
                )
                if cas_inv.rowcount != 1:
                    raise ConcurrencyConflictError(
                        f"Concurrent stock update for {prod.sku} in {warehouse.name}; retry order."
                    )
                self.db.expire(inv)

            # Re-read fresh customer credit balance & policy rules inside write transaction
            customer = (
                self.db.query(Customer)
                .filter(Customer.id == customer_id, Customer.distributor_id == dist_id)
                .with_for_update()
                .first()
            )
            policy_eval = evaluate_order_risk(
                self.db,
                distributor_id=dist_id,
                customer=customer,
                total_amount=total_amount,
                stock_sufficient=True,
                inventories=locked_inventories,
            )
            if policy_eval.risk_tier == "CLARIFICATION_REQUIRED":
                raise ValueError("; ".join(policy_eval.risk_reasons))

            projected_balance = customer.outstanding_balance + total_amount
            requires_approval = policy_eval.requires_approval
            breach_amount = max(Decimal("0.00"), projected_balance - customer.credit_limit)
            combined_reason = "; ".join(policy_eval.risk_reasons)

            order_status = "PENDING_APPROVAL" if (requires_approval and not force_with_approval) else "CONFIRMED"

            order_num = self.generate_order_number(dist_id)
            order = Order(
                distributor_id=dist_id,
                order_number=order_num,
                customer_id=customer_id,
                warehouse_id=warehouse_id,
                status=order_status,
                order_type="SALES_ORDER",
                subtotal=subtotal,
                gst_amount=gst_total,
                total_amount=total_amount,
                created_by_id=user_id,
                voice_transcript=voice_transcript,
                approval_required=requires_approval,
                approval_reason=combined_reason if requires_approval else None,
                idempotency_key=idempotency_key,
                payload_hash=payload_hash,
                version=1,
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
                    notes=it["notes"],
                ))

            if order_status == "PENDING_APPROVAL":
                expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
                    hours=policy_eval.approval_expiry_hours
                )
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
                        f"{combined_reason}. Order ₹{total_amount:,.2f}, projected balance ₹{projected_balance:,.2f} "
                        f"vs limit ₹{customer.credit_limit:,.2f}."
                    ),
                    order_version=order.version,
                    policy_version=policy_eval.policy_version,
                    policy_snapshot_json=policy_eval.policy_snapshot_json,
                    expires_at=expires_at,
                ))
            else:
                cust_stmt = (
                    update(Customer)
                    .where(
                        Customer.id == customer.id,
                        Customer.distributor_id == dist_id,
                        Customer.version == customer.version,
                    )
                    .values(
                        outstanding_balance=Customer.outstanding_balance + total_amount,
                        version=Customer.version + 1,
                    )
                )
                if not force_with_approval:
                    cust_stmt = cust_stmt.where(
                        (Customer.outstanding_balance + total_amount) <= Customer.credit_limit
                    )
                cas_cust = self.db.execute(cust_stmt)
                if cas_cust.rowcount != 1:
                    raise ConcurrencyConflictError("Concurrent customer credit limit update; retry order.")
                self.db.expire(customer)
                customer_refreshed = self.db.query(Customer).filter(Customer.id == customer.id).first()

                tally_xml = generate_tally_sales_order_xml(
                    order,
                    customer_refreshed,
                    processed_items,
                    warehouse_name=warehouse.name,
                )
                enqueue_tally_sync(self.db, order.id, tally_xml, distributor_id=dist_id)

            self.db.add(AuditLog(
                distributor_id=dist_id,
                entity_type="ORDER",
                entity_id=order.id,
                action="SALES_ORDER_CREATED",
                user_id=user_id,
                details=f"Order {order.order_number} created with status {order.status}. Total: ₹{total_amount:,.2f}",
            ))

            self.db.commit()
            self.db.refresh(order)
            return order
        except Exception:
            self.db.rollback()
            raise

    def cancel_sales_order(self, order_id: int, user_id: int, reason: Optional[str] = None) -> Order:
        """Atomically cancel a sales order within distributor boundary and release reserved stock & credit."""
        try:
            begin_immediate_write(self.db)

            user = self.db.query(User).filter(User.id == user_id, User.is_active == True).first()
            if not user:
                raise ValueError(f"Active user with ID {user_id} does not exist.")
            dist_id = self.distributor_id if self.distributor_id is not None else user.distributor_id
            if user.distributor_id != dist_id:
                raise ValueError("Cross-distributor user reference rejected.")
            lock_tenant_order_writes(self.db, dist_id)

            order = (
                self.db.query(Order)
                .filter(Order.id == order_id, Order.distributor_id == dist_id)
                .with_for_update()
                .first()
            )
            if not order:
                raise OrderNotFoundError("Order not found.")
            if order.status == "CANCELLED":
                self.db.rollback()
                return order
            if order.status == "SYNCED":
                raise ValueError("Cannot cancel an order that has already been synced to Tally.")

            previous_status = order.status
            cas_order = self.db.execute(
                update(Order)
                .where(
                    Order.id == order.id,
                    Order.distributor_id == dist_id,
                    Order.version == order.version,
                    Order.status == previous_status,
                )
                .values(status="CANCELLED", version=Order.version + 1)
            )
            if cas_order.rowcount != 1:
                raise ConcurrencyConflictError("Concurrent order modification during cancellation.")
            self.db.expire(order)

            # Aggregate duplicate product lines on release too
            release_qty_by_pid: Dict[int, int] = {}
            for it in order.items:
                release_qty_by_pid[it.product_id] = release_qty_by_pid.get(it.product_id, 0) + it.quantity

            for pid in sorted(release_qty_by_pid.keys()):
                rel_qty = release_qty_by_pid[pid]
                inv = (
                    self.db.query(Inventory)
                    .filter(
                        Inventory.distributor_id == dist_id,
                        Inventory.product_id == pid,
                        Inventory.warehouse_id == order.warehouse_id,
                    )
                    .with_for_update()
                    .first()
                )
                if inv:
                    new_reserved = max(0, inv.reserved - rel_qty)
                    cas_inv = self.db.execute(
                        update(Inventory)
                        .where(Inventory.id == inv.id, Inventory.version == inv.version)
                        .values(reserved=new_reserved, version=Inventory.version + 1)
                    )
                    if cas_inv.rowcount != 1:
                        raise ConcurrencyConflictError("Concurrent inventory update during cancellation.")
                    self.db.expire(inv)

            if previous_status == "CONFIRMED":
                customer = (
                    self.db.query(Customer)
                    .filter(Customer.id == order.customer_id, Customer.distributor_id == dist_id)
                    .with_for_update()
                    .first()
                )
                if customer:
                    new_balance = max(Decimal("0.00"), customer.outstanding_balance - order.total_amount)
                    self.db.execute(
                        update(Customer)
                        .where(Customer.id == customer.id, Customer.version == customer.version)
                        .values(outstanding_balance=new_balance, version=Customer.version + 1)
                    )
                    self.db.expire(customer)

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
                details=f"Order {order.order_number} cancelled from {previous_status}. Reason: {reason or 'Operator request'}",
            ))

            self.db.commit()
            order = self.db.query(Order).filter(Order.id == order_id).first()
            return order
        except Exception:
            self.db.rollback()
            raise
