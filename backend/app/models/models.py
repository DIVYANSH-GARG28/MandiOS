from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    BigInteger, Column, Index, Integer, LargeBinary, String, Text, Boolean, Numeric, DateTime, ForeignKey, UniqueConstraint, CheckConstraint
)
from sqlalchemy.orm import relationship
from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Distributor(Base):
    __tablename__ = "distributors"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(40), unique=True, index=True, nullable=False)
    name = Column(String(150), nullable=False)
    city = Column(String(80), default="Delhi NCR")
    state = Column(String(80), default="Delhi")
    gstin = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow)
    next_order_number = Column(BigInteger, nullable=False, server_default="1")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("distributor_id", "username", name="uq_distributor_username"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    username = Column(String(50), index=True, nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False)  # operator, owner, accountant
    pin_hash = Column(String(255), nullable=False)
    token_version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    distributor = relationship("Distributor")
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
    __table_args__ = (
        UniqueConstraint("distributor_id", "code", name="uq_distributor_warehouse_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    code = Column(String(20), index=True, nullable=False)  # BAWANA, BHAGIRATH, NOIDA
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
    __table_args__ = (
        Index("ix_customers_tenant_active_name_id", "distributor_id", "is_active", "name", "id"),
        UniqueConstraint("distributor_id", "code", name="uq_distributor_customer_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    code = Column(String(20), index=True, nullable=False)
    name = Column(String(150), index=True, nullable=False)
    alias_names = Column(Text, nullable=True)
    phone = Column(String(20), nullable=False)
    gstin = Column(String(20), nullable=True)
    city = Column(String(50), default="Delhi")
    state = Column(String(50), default="Delhi")
    credit_limit = Column(Numeric(12, 2), default=Decimal("100000.00"), nullable=False)
    outstanding_balance = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tier = Column(String(10), default="A")  # A, B, C
    payment_terms = Column(String(30), default="15_days")
    version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    orders = relationship("Order", back_populates="customer")
    approval_requests = relationship("ApprovalRequest", back_populates="customer")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("ix_products_tenant_active_id", "distributor_id", "is_active", "id"),
        Index("ix_products_tenant_active_watts", "distributor_id", "is_active", "wattage"),
        UniqueConstraint("distributor_id", "sku", name="uq_distributor_product_sku"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    sku = Column(String(50), index=True, nullable=False)
    brand = Column(String(50), index=True, nullable=False)
    category = Column(String(50), index=True, nullable=False)
    model_name = Column(String(150), nullable=False)
    wattage = Column(Integer, nullable=True)
    color_cct = Column(String(30), nullable=True)
    pack_size = Column(Integer, default=20, nullable=False)
    unit = Column(String(10), default="PCS", nullable=False)
    base_price = Column(Numeric(10, 2), nullable=False)
    gst_rate = Column(Numeric(5, 2), default=Decimal("18.00"), nullable=False)
    reorder_level = Column(Integer, default=50, nullable=False)
    aliases = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)

    inventories = relationship("Inventory", back_populates="product")
    order_items = relationship("OrderItem", back_populates="product")


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        Index("ix_inventory_tenant_warehouse_id", "distributor_id", "warehouse_id", "id"),
        UniqueConstraint("warehouse_id", "product_id", name="uq_warehouse_product"),
        CheckConstraint("on_hand >= 0", name="ck_inventory_on_hand_nonneg"),
        CheckConstraint("reserved >= 0", name="ck_inventory_reserved_nonneg"),
        CheckConstraint("damaged >= 0", name="ck_inventory_damaged_nonneg"),
        CheckConstraint("blocked >= 0", name="ck_inventory_blocked_nonneg"),
        CheckConstraint(
            "on_hand >= damaged + blocked",
            name="ck_inventory_damaged_blocked_within_on_hand",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    on_hand = Column(Integer, default=0, nullable=False)
    reserved = Column(Integer, default=0, nullable=False)
    damaged = Column(Integer, default=0, nullable=False)
    blocked = Column(Integer, default=0, nullable=False)
    version = Column(Integer, default=1, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    warehouse = relationship("Warehouse", back_populates="inventories")
    product = relationship("Product", back_populates="inventories")

    @property
    def available_stock(self) -> int:
        avail = self.on_hand - self.reserved - self.damaged - self.blocked
        return max(0, avail)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_tenant_status_id", "distributor_id", "status", "id"),
        Index("ix_orders_tenant_customer_id", "distributor_id", "customer_id", "id"),
        Index("ix_orders_tenant_warehouse_id", "distributor_id", "warehouse_id", "id"),
        UniqueConstraint("distributor_id", "order_number", name="uq_distributor_order_number"),
        UniqueConstraint("distributor_id", "idempotency_key", name="uq_distributor_idempotency_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    order_number = Column(String(30), index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=False)
    status = Column(String(30), default="DRAFT", index=True, nullable=False)
    order_type = Column(String(30), default="SALES_ORDER", nullable=False)
    subtotal = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    gst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    voice_transcript = Column(Text, nullable=True)
    approval_required = Column(Boolean, default=False)
    approval_reason = Column(Text, nullable=True)
    idempotency_key = Column(String(64), nullable=True)
    payload_hash = Column(String(64), nullable=True)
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
    __table_args__ = (
        Index("ix_order_items_order_product", "order_id", "product_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    pack_units = Column(String(20), default="PCS", nullable=False)
    cartons = Column(Numeric(6, 2), nullable=True)
    unit_price = Column(Numeric(10, 2), nullable=False)
    total_price = Column(Numeric(12, 2), nullable=False)
    gst_amount = Column(Numeric(10, 2), nullable=False)
    notes = Column(String(255), nullable=True)

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (
        Index("ix_approvals_tenant_status_id", "distributor_id", "status", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    reviewed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(20), default="PENDING", index=True, nullable=False)
    breach_amount = Column(Numeric(12, 2), nullable=False)
    credit_limit = Column(Numeric(12, 2), nullable=False)
    current_outstanding = Column(Numeric(12, 2), nullable=False)
    order_amount = Column(Numeric(12, 2), nullable=False)
    reason = Column(Text, nullable=False)
    order_version = Column(Integer, nullable=False)
    policy_version = Column(Integer, nullable=True)
    policy_snapshot_json = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    owner_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    reviewed_at = Column(DateTime, nullable=True)

    order = relationship("Order", back_populates="approval_request")
    customer = relationship("Customer", back_populates="approval_requests")
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])


class TallyQueue(Base):
    __tablename__ = "tally_queue"
    __table_args__ = (
        Index("ix_tally_tenant_status_id", "distributor_id", "status", "id"),
        Index("ix_tally_expired_lease", "status", "lease_expires_at"),
        UniqueConstraint("order_id", name="uq_tally_queue_order_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    status = Column(String(40), default="PENDING", index=True, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    last_error = Column(Text, nullable=True)
    tally_xml = Column(Text, nullable=False)
    lease_owner = Column(String(64), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    next_retry_at = Column(DateTime, nullable=True)
    tally_voucher_guid = Column(String(64), nullable=True)
    version = Column(Integer, default=1, nullable=False)
    sync_timestamp = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    order = relationship("Order", back_populates="tally_entry")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    entity_type = Column(String(30), index=True, nullable=False)
    entity_id = Column(Integer, nullable=True)
    action = Column(String(50), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="audit_logs")


class OrderDraftRecord(Base):
    __tablename__ = "order_drafts"
    __table_args__ = (
        Index("ix_drafts_tenant_user_status", "distributor_id", "user_id", "status", "updated_at"),
    )

    id = Column(String(36), primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    warehouse_id = Column(Integer, ForeignKey("warehouses.id"), nullable=True)
    status = Column(String(30), default="DRAFT", index=True, nullable=False)
    version = Column(Integer, default=1, nullable=False)
    payload_json = Column(Text, nullable=False)
    last_transcript = Column(Text, nullable=True)
    converted_order_id = Column(Integer, ForeignKey("orders.id"), nullable=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class IntakeEvent(Base):
    __tablename__ = "intake_events"
    __table_args__ = (
        UniqueConstraint("distributor_id", "external_message_id", name="uq_distributor_intake_ext_msg_id"),
    )

    id = Column(String(36), primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    channel = Column(String(30), nullable=False, index=True)
    external_message_id = Column(String(128), nullable=True, index=True)
    sender_ref = Column(String(128), nullable=True)
    raw_payload_text = Column(Text, nullable=True)
    extracted_text = Column(Text, nullable=False)
    confidence = Column(Numeric(5, 2), nullable=True)
    uncertain_fields_json = Column(Text, nullable=True)
    processing_state = Column(String(30), default="RECEIVED", nullable=False)
    draft_id = Column(String(36), ForeignKey("order_drafts.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)


class BusinessRule(Base):
    __tablename__ = "business_rules"
    __table_args__ = (
        UniqueConstraint("distributor_id", name="uq_distributor_business_rule"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    version = Column(Integer, default=1, nullable=False)
    routine_max_order_amount = Column(Numeric(12, 2), default=Decimal("100000.00"), nullable=False)
    allowed_routine_tiers = Column(String(40), default="A,B", nullable=False)
    credit_breach_requires_approval = Column(Boolean, default=True, nullable=False)
    max_discount_pct = Column(Numeric(5, 2), default=Decimal("5.00"), nullable=False)
    allow_partial_fulfillment = Column(Boolean, default=True, nullable=False)
    approval_expiry_hours = Column(Integer, default=24, nullable=False)
    max_stock_age_hours = Column(Integer, default=168, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class LearnedAlias(Base):
    __tablename__ = "learned_aliases"
    __table_args__ = (
        UniqueConstraint(
            "distributor_id",
            "entity_type",
            "phrase_normalized",
            "context_customer_id",
            "entity_id",
            name="uq_learned_alias_binding",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    entity_type = Column(String(20), nullable=False, index=True)  # PRODUCT or CUSTOMER
    entity_id = Column(Integer, nullable=False, index=True)
    phrase_normalized = Column(String(180), nullable=False, index=True)
    context_customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    source = Column(String(40), nullable=False)
    confidence_count = Column(Integer, default=1, nullable=False)
    status = Column(String(20), default="ACTIVE", index=True, nullable=False)  # ACTIVE, CONFLICTING, REVOKED
    conflict_note = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    revoked_at = Column(DateTime, nullable=True)


class WhatsAppActionToken(Base):
    __tablename__ = "whatsapp_action_tokens"

    jti = Column(String(64), primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    action_type = Column(String(30), nullable=False)
    target_id = Column(String(64), nullable=False)
    used_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utcnow)


class OrderSessionEvent(Base):
    __tablename__ = "order_session_events"
    __table_args__ = (
        Index("ix_events_tenant_draft", "distributor_id", "draft_id"),
        Index("ix_events_tenant_order", "distributor_id", "order_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    session_id = Column(String(80), nullable=True, index=True)
    draft_id = Column(String(64), nullable=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=True, index=True)
    intake_channel = Column(String(30), nullable=False, default="VOICE_LIVE", index=True)
    outcome = Column(String(30), nullable=False, default="STARTED", index=True)
    routine_eligible_at_intake = Column(Boolean, default=True, nullable=False)
    clarification_count = Column(Integer, default=0, nullable=False)
    exception_count = Column(Integer, default=0, nullable=False)
    processing_duration_ms = Column(Integer, nullable=True)
    is_demo = Column(Boolean, default=False, nullable=False, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class IncidentReport(Base):
    __tablename__ = "incident_reports"

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=True, index=True)
    session_event_id = Column(Integer, ForeignKey("order_session_events.id"), nullable=True)
    category = Column(String(40), nullable=False, default="OTHER")
    severity = Column(String(20), nullable=False, default="MEDIUM")
    status = Column(String(20), nullable=False, default="OPEN", index=True)
    title = Column(String(180), nullable=False)
    description = Column(Text, nullable=False)
    resolution_notes = Column(Text, nullable=True)
    reported_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    resolved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    resolved_at = Column(DateTime, nullable=True)


class ProductEmbedding(Base):
    __tablename__ = "product_embeddings"
    __table_args__ = (
        UniqueConstraint("product_id", "model_version", name="uq_product_embedding_version"),
        Index("ix_prod_emb_tenant_version_prod", "distributor_id", "model_version", "product_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    distributor_id = Column(Integer, ForeignKey("distributors.id"), nullable=False, index=True, default=1)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    model_version = Column(String(120), nullable=False)
    text_digest = Column(String(64), nullable=False)
    embedding_dim = Column(Integer, nullable=False)
    vector_blob = Column(LargeBinary, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
