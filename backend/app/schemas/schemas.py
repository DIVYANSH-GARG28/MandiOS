from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, ConfigDict, Field

# User Schemas
class UserBase(BaseModel):
    username: str
    full_name: str
    role: str

class UserRead(UserBase):
    id: int
    distributor_id: Optional[int] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)

# Warehouse Schemas
class WarehouseRead(BaseModel):
    id: int
    code: str
    name: str
    city: str
    address: str
    contact_phone: Optional[str] = None
    contact_person: Optional[str] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)

# Customer Schemas
class CustomerBase(BaseModel):
    code: str
    name: str
    phone: str
    city: str
    state: str
    credit_limit: Decimal
    outstanding_balance: Decimal
    tier: str
    payment_terms: str

class CustomerRead(CustomerBase):
    id: int
    gstin: Optional[str] = None
    alias_names: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

# Product Schemas
class ProductBase(BaseModel):
    sku: str
    brand: str
    category: str
    model_name: str
    wattage: Optional[int] = None
    color_cct: Optional[str] = None
    pack_size: int
    unit: str
    base_price: Decimal
    gst_rate: Decimal
    reorder_level: int

class ProductRead(ProductBase):
    id: int
    aliases: Optional[str] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)

# Inventory Schemas
class InventoryRead(BaseModel):
    id: int
    warehouse_id: int
    warehouse_name: Optional[str] = None
    product_id: int
    product_sku: Optional[str] = None
    product_name: Optional[str] = None
    on_hand: int
    reserved: int
    damaged: int
    blocked: int
    available_stock: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# Order Item Schemas
class OrderItemBase(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0, le=1_000_000)
    pack_units: str = "PCS"
    cartons: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    total_price: Optional[Decimal] = None
    gst_amount: Optional[Decimal] = None
    notes: Optional[str] = None


class OrderItemRead(OrderItemBase):
    id: int
    unit_price: Decimal
    total_price: Decimal
    gst_amount: Decimal
    product_sku: Optional[str] = None
    product_name: Optional[str] = None
    product_brand: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# Order Schemas
class OrderDraftItem(BaseModel):
    product_id: Optional[int] = None
    sku: Optional[str] = None
    brand: Optional[str] = None
    category: Optional[str] = None
    wattage: Optional[int] = None
    color_cct: Optional[str] = None
    quantity: int = 0
    quantity_needs_review: bool = False
    pack_units: str = "PCS"  # PCS or CARTON
    cartons: Optional[float] = None
    unit_price: Decimal = Decimal("0.00")
    total_price: Decimal = Decimal("0.00")
    gst_amount: Decimal = Decimal("0.00")
    resolved: bool = False
    notes: Optional[str] = None

class OrderDraft(BaseModel):
    draft_id: Optional[str] = None
    version: int = 1
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    warehouse_id: Optional[int] = None
    warehouse_name: Optional[str] = None
    warehouse_code: Optional[str] = None
    items: List[OrderDraftItem] = []
    subtotal: Decimal = Decimal("0.00")
    gst_amount: Decimal = Decimal("0.00")
    total_amount: Decimal = Decimal("0.00")
    status: str = "DRAFT"
    expires_at: Optional[datetime] = None


class LearnedAliasSpec(BaseModel):
    entity_type: str = "PRODUCT"
    entity_id: int
    phrase: str
    context_customer_id: Optional[int] = None


class OrderCreate(BaseModel):
    customer_id: int
    warehouse_id: int
    items: List[OrderItemBase]
    voice_transcript: Optional[str] = None
    idempotency_key: Optional[str] = None
    draft_id: Optional[str] = None
    learned_aliases: Optional[List[LearnedAliasSpec]] = None

class OrderRead(BaseModel):
    id: int
    order_number: str
    customer_id: int
    customer_name: Optional[str] = None
    warehouse_id: int
    warehouse_name: Optional[str] = None
    status: str
    order_type: str
    subtotal: Decimal
    gst_amount: Decimal
    total_amount: Decimal
    created_by_id: int
    created_by_name: Optional[str] = None
    voice_transcript: Optional[str] = None
    approval_required: bool
    approval_reason: Optional[str] = None
    version: int
    created_at: datetime
    updated_at: datetime
    items: List[OrderItemRead] = []
    tally_status: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# Approval Schemas
class ApprovalRequestRead(BaseModel):
    id: int
    order_id: int
    order_number: Optional[str] = None
    customer_id: int
    customer_name: Optional[str] = None
    status: str
    breach_amount: Decimal
    credit_limit: Decimal
    current_outstanding: Decimal
    order_amount: Decimal
    reason: str
    order_version: int
    owner_notes: Optional[str] = None
    created_at: datetime
    reviewed_at: Optional[datetime] = None
    requested_by_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class ApprovalActionRequest(BaseModel):
    approval_id: int
    action: str  # 'APPROVE' or 'REJECT'
    owner_pin: str
    notes: Optional[str] = None

# Tally Schemas
class TallyQueueRead(BaseModel):
    id: int
    order_id: int
    order_number: Optional[str] = None
    customer_name: Optional[str] = None
    status: str
    attempts: int
    last_error: Optional[str] = None
    tally_xml: str
    next_retry_at: Optional[datetime] = None
    tally_voucher_guid: Optional[str] = None
    sync_timestamp: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

# Audit Log Schema
class AuditLogRead(BaseModel):
    id: int
    entity_type: str
    entity_id: Optional[int] = None
    action: str
    user_name: Optional[str] = None
    details: Optional[str] = None
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)

# Voice UX Schemas
class ClarificationOption(BaseModel):
    field: str  # 'product', 'customer', 'warehouse', 'quantity'
    label: str
    value: Any
    detail: Optional[str] = None
    confidence: float = 0.0
    item_index: Optional[int] = None


class StockValidationDetail(BaseModel):
    product_id: int
    sku: str
    requested_qty: int
    available_stock: int
    on_hand: int
    reserved: int
    damaged: int
    blocked: int
    is_sufficient: bool
    alternative_warehouses: List[Dict[str, Any]] = []


class CreditValidationDetail(BaseModel):
    customer_id: int
    credit_limit: Decimal
    outstanding_balance: Decimal
    order_amount: Decimal
    projected_balance: Decimal
    breach_amount: Decimal
    is_breached: bool
    requires_approval: bool


class VoiceProcessRequest(BaseModel):
    text: str
    session_id: Optional[str] = None
    draft_id: Optional[str] = None
    expected_version: Optional[int] = None
    existing_draft: Optional[OrderDraft] = None
    selected_warehouse_id: Optional[int] = None
    audio_derived: bool = False
    audio_uncertain: bool = False
    user_id: int = 1


class VoiceProcessResponse(BaseModel):
    step: str  # TRANSCRIBING, PARSING, RESOLVING, VALIDATING, CLARIFICATION, APPROVAL_PENDING, REVIEW, COMMITTED, FAILED
    speech_response: str
    transcript: str
    normalized_text: str
    intent: str  # CREATE_ORDER, STOCK_ENQUIRY, BALANCE_ENQUIRY, STATUS_CHECK, CORRECTION, ADD_ITEM, REMOVE_ITEM, CANCEL
    draft: OrderDraft
    clarifications: List[ClarificationOption] = []
    stock_validation: Optional[StockValidationDetail] = None
    item_validations: List[StockValidationDetail] = []
    credit_validation: Optional[CreditValidationDetail] = None
    validation_passed: bool = False
    validation_messages: List[str] = []
    can_confirm: bool = False
    requires_approval: bool = False
    risk_tier: str = "LOW_RISK_ROUTINE"
    risk_reasons: List[str] = []


class BusinessRuleRead(BaseModel):
    id: int
    distributor_id: int
    version: int
    routine_max_order_amount: Decimal
    allowed_routine_tiers: str
    credit_breach_requires_approval: bool
    max_discount_pct: Decimal
    allow_partial_fulfillment: bool
    approval_expiry_hours: int
    max_stock_age_hours: int

    model_config = ConfigDict(from_attributes=True)


class BusinessRuleUpdate(BaseModel):
    routine_max_order_amount: Decimal = Field(..., gt=0, le=100_000_000)
    allowed_routine_tiers: str = Field(..., min_length=1, max_length=40)
    credit_breach_requires_approval: bool = True
    max_discount_pct: Decimal = Field(..., ge=0, le=50)
    allow_partial_fulfillment: bool = True
    approval_expiry_hours: int = Field(..., ge=1, le=720)
    max_stock_age_hours: int = Field(..., ge=1, le=8760)
