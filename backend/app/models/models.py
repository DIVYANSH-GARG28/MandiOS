from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, Numeric, DateTime, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import relationship
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False)  # operator, owner, accountant
    pin_hash = Column(String(255), nullable=False)
    token_version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    orders = relationship("Order", back_populates="created_by_user", foreign_keys="Order.created_by_id")
    audit_logs = relationship("AuditLog", back_populates="user")


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(64), unique=True, index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, default=utcnow)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, index=True, nullable=False)  # BAWANA, BHAGIRATH, NOIDA
    name = Column(String(100), nullable=False)
    city = Column(String(50), default="Delhi NCR")
    address = Column(String(255), nullable=False)
    contact_phone = Column(String(20), nullable=True)
    contact_person = Column(String(100), nullable=True)
    is_active = Column(Boolean, default=True)

    inventories = relationship("Inventory", back_populates="warehouse")
    orders = relationship("Order", back_populates="warehouse")


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, index=True, nullable=False)
    name = Column(String(150), index=True, nullable=False)
    alias_names = Column(Text, nullable=True)  # JSON or comma-separated colloquial aliases
    phone = Column(String(20), nullable=False)
    gstin = Column(String(20), nullable=True)
    city = Column(String(50), default="Delhi")
    state = Column(String(50), default="Delhi")
    credit_limit = Column(Numeric(12, 2), default=Decimal("100000.00"), nullable=False)
    outstanding_balance = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tier = Column(String(10), default="A")  # A (wholesale preferred), B, C
    payment_terms = Column(String(30), default="15_days")  # immediate, 7_days, 15_days, 30_days
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    orders = relationship("Order", back_populates="customer")
    approval_requests = relationship("ApprovalRequest", back_populates="customer")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String(50), unique=True, index=True, nullable=False)
    brand = Column(String(50), index=True, nullable=False)  # Philips, Havells, Syska, etc.
    category = Column(String(50), index=True, nullable=False)  # Panel, Batten, COB, Flood, Street, Strip, Chandelier
    model_name = Column(String(150), nullable=False)
    wattage = Column(Integer, nullable=True)  # e.g., 7, 9, 12, 18, 24, 36, 50, 100
    color_cct = Column(String(30), nullable=True)  # Cool White (6500K), Warm White (3000K), Natural White (4000K), RGB
    pack_size = Column(Integer, default=20, nullable=False)  # Pieces per master carton
    unit = Column(String(10), default="PCS", nullable=False)
    base_price = Column(Numeric(10, 2), nullable=False)  # Wholesale unit price
    gst_rate = Column(Numeric(5, 2), default=Decimal("18.00"), nullable=False)  # GST percentage
    reorder_level = Column(Integer, default=50, nullable=False)
    aliases = Column(Text, nullable=True)  # JSON or comma-separated colloquial names / terms
    is_active = Column(Boolean, default=True)

    inventories = relationship("Inventory", back_populates="product")
    order_items = relationship("OrderItem", back_populates="product")


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "product_id", name="uq_warehouse_product"),
    )

    id = Column(Integer, primary_key=True, index=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    on_hand = Column(Integer, default=0, nullable=False)
    reserved = Column(Integer, default=0, nullable=False)
    damaged = Column(Integer, default=0, nullable=False)
    blocked = Column(Integer, default=0, nullable=False)
    version = Column(Integer, default=1, nullable=False)  # Optimistic concurrency control
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    warehouse = relationship("Warehouse", back_populates="inventories")
    product = relationship("Product", back_populates="inventories")

    @property
    def available_stock(self) -> int:
        # Strict wholesale formula: Available Stock = On-Hand − Reserved − Damaged − Blocked
        avail = self.on_hand - self.reserved - self.damaged - self.blocked
        return max(0, avail)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String(30), unique=True, index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    status = Column(String(30), default="DRAFT", index=True, nullable=False)  
    # DRAFT, PENDING_APPROVAL, CONFIRMED, CANCELLED, SYNCED
    order_type = Column(String(30), default="SALES_ORDER", nullable=False)  # Distinct from INVOICE
    subtotal = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    gst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    voice_transcript = Column(Text, nullable=True)
    approval_required = Column(Boolean, default=False)
    approval_reason = Column(Text, nullable=True)
    idempotency_key = Column(String(64), unique=True, nullable=True)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    customer = relationship("Customer", back_populates="orders")
    warehouse = relationship("Warehouse", back_populates="orders")
    created_by_user = relationship("User", back_populates="orders", foreign_keys=[created_by_id])
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    approval_request = relationship("ApprovalRequest", back_populates="order", uselist=False)
    tally_entry = relationship("TallyQueue", back_populates="order", uselist=False)


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    pack_units = Column(String(20), default="PCS", nullable=False)  # PCS or CARTON
    cartons = Column(Numeric(6, 2), nullable=True)
    unit_price = Column(Numeric(10, 2), nullable=False)
    total_price = Column(Numeric(12, 2), nullable=False)
    gst_amount = Column(Numeric(10, 2), nullable=False)
    notes = Column(String(255), nullable=True)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    reviewed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(20), default="PENDING", index=True, nullable=False)  # PENDING, APPROVED, REJECTED
    breach_amount = Column(Numeric(12, 2), nullable=False)
    credit_limit = Column(Numeric(12, 2), nullable=False)
    current_outstanding = Column(Numeric(12, 2), nullable=False)
    order_amount = Column(Numeric(12, 2), nullable=False)
    reason = Column(Text, nullable=False)
    order_version = Column(Integer, nullable=False)  # Version binding to prevent race updates
    owner_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    reviewed_at = Column(DateTime, nullable=True)

    order = relationship("Order", back_populates="approval_request")
    customer = relationship("Customer", back_populates="approval_requests")
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])


class TallyQueue(Base):
    __tablename__ = "tally_queue"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    status = Column(String(20), default="PENDING", index=True, nullable=False)  # PENDING, SYNCED, FAILED
    attempts = Column(Integer, default=0, nullable=False)
    last_error = Column(Text, nullable=True)
    tally_xml = Column(Text, nullable=False)
    sync_timestamp = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    order = relationship("Order", back_populates="tally_entry")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String(30), index=True, nullable=False)  # ORDER, INVENTORY, APPROVAL, TALLY, VOICE
    entity_id = Column(Integer, nullable=True)
    action = Column(String(50), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="audit_logs")
