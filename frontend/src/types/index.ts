export interface User {
  id: number;
  username: string;
  full_name: string;
  role: 'operator' | 'owner' | 'accountant';
  is_active: boolean;
}

export interface Warehouse {
  id: number;
  code: string;
  name: string;
  city: string;
  address: string;
  contact_phone?: string;
  contact_person?: string;
  is_active: boolean;
}

export interface Customer {
  id: number;
  code: string;
  name: string;
  phone: string;
  gstin?: string;
  city: string;
  state: string;
  credit_limit: number;
  outstanding_balance: number;
  tier: string;
  payment_terms: string;
  alias_names?: string;
  is_active: boolean;
}

export interface Product {
  id: number;
  sku: string;
  brand: string;
  category: string;
  model_name: string;
  wattage?: number;
  color_cct?: string;
  pack_size: number;
  unit: string;
  base_price: number;
  gst_rate: number;
  reorder_level: number;
  aliases?: string;
  is_active: boolean;
}

export interface InventoryItem {
  id: number;
  warehouse_id: number;
  warehouse_name: string;
  product_id: number;
  product_sku: string;
  product_name: string;
  on_hand: number;
  reserved: number;
  damaged: number;
  blocked: number;
  available_stock: number;
  updated_at: string;
}

export interface OrderDraftItem {
  product_id?: number;
  sku?: string;
  brand?: string;
  category?: string;
  wattage?: number;
  color_cct?: string;
  quantity: number;
  pack_units: string;
  cartons?: number;
  unit_price: number;
  total_price: number;
  gst_amount: number;
  resolved: boolean;
  quantity_needs_review?: boolean;
  notes?: string;
}

export interface OrderDraft {
  draft_id?: string;
  version?: number;
  customer_id?: number;
  customer_name?: string;
  warehouse_id?: number;
  warehouse_name?: string;
  warehouse_code?: string;
  items: OrderDraftItem[];
  subtotal: number;
  gst_amount: number;
  total_amount: number;
  status: string;
  expires_at?: string;
}

export interface ClarificationOption {
  field: string;
  label: string;
  value: any;
  detail?: string;
  confidence: number;
  item_index?: number;
}

export interface StockValidationDetail {
  product_id: number;
  sku: string;
  requested_qty: number;
  available_stock: number;
  on_hand: number;
  reserved: number;
  damaged: number;
  blocked: number;
  is_sufficient: boolean;
  alternative_warehouses: Array<{
    warehouse_id: number;
    warehouse_name: string;
    warehouse_code: string;
    available_stock: number;
  }>;
}

export interface CreditValidationDetail {
  customer_id: number;
  credit_limit: number;
  outstanding_balance: number;
  order_amount: number;
  projected_balance: number;
  breach_amount: number;
  is_breached: boolean;
  requires_approval: boolean;
}

export interface VoiceProcessResponse {
  step: 'IDLE' | 'LISTENING' | 'TRANSCRIBING' | 'PARSING' | 'RESOLVING' | 'VALIDATING' | 'VALIDATED' | 'CLARIFICATION' | 'APPROVAL_REQUIRED' | 'STOCK_ISSUE' | 'REVIEW' | 'COMMITTING' | 'COMMITTED' | 'COMPLETED' | 'FAILED';
  speech_response: string;
  transcript: string;
  normalized_text: string;
  intent: string;
  draft: OrderDraft;
  clarifications: ClarificationOption[];
  stock_validation?: StockValidationDetail;
  item_validations?: StockValidationDetail[];
  credit_validation?: CreditValidationDetail;
  validation_passed: boolean;
  validation_messages: string[];
  can_confirm: boolean;
  requires_approval: boolean;
  risk_tier?: 'LOW_RISK_ROUTINE' | 'CLARIFICATION_REQUIRED' | 'HIGH_RISK_EXCEPTION';
  risk_reasons?: string[];
}

export interface BusinessRule {
  id: number;
  distributor_id: number;
  version: number;
  routine_max_order_amount: number;
  allowed_routine_tiers: string;
  credit_breach_requires_approval: boolean;
  max_discount_pct: number;
  allow_partial_fulfillment: boolean;
  approval_expiry_hours: number;
  max_stock_age_hours: number;
}

export interface OrderItem {
  id: number;
  product_id: number;
  product_sku: string;
  product_name: string;
  product_brand: string;
  quantity: number;
  pack_units: string;
  cartons?: number;
  unit_price: number;
  total_price: number;
  gst_amount: number;
  notes?: string;
}

export interface Order {
  id: number;
  order_number: string;
  customer_id: number;
  customer_name: string;
  warehouse_id: number;
  warehouse_name: string;
  status: string;
  order_type: string;
  subtotal: number;
  gst_amount: number;
  total_amount: number;
  created_by_id: number;
  created_by_name: string;
  voice_transcript?: string;
  approval_required: boolean;
  approval_reason?: string;
  version: number;
  created_at: string;
  updated_at: string;
  items: OrderItem[];
  tally_status?: string;
}

export interface ApprovalRequest {
  id: number;
  order_id: number;
  order_number?: string;
  customer_id: number;
  customer_name?: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  breach_amount: number;
  credit_limit: number;
  current_outstanding: number;
  order_amount: number;
  reason: string;
  order_version: number;
  owner_notes?: string;
  created_at: string;
  reviewed_at?: string;
  requested_by_name?: string;
}

export interface TallyQueueItem {
  id: number;
  order_id: number;
  order_number?: string;
  customer_name?: string;
  status: 'PENDING' | 'SYNCING' | 'SYNCED' | 'FAILED' | 'UNKNOWN_NEEDS_RECONCILIATION';
  attempts: number;
  last_error?: string;
  tally_xml: string;
  next_retry_at?: string;
  tally_voucher_guid?: string;
  sync_timestamp?: string;
  created_at: string;
}

export interface DashboardStats {
  today_orders_count: number;
  total_orders_count: number;
  today_revenue: number;
  total_revenue: number;
  pending_approvals_count: number;
  pending_tally_count: number;
  failed_tally_count: number;
  low_stock_count: number;
  low_stock_items: Array<{
    product_name: string;
    sku: string;
    warehouse: string;
    available: number;
    reorder_level: number;
  }>;
  warehouse_stats: Array<{
    id: number;
    code: string;
    name: string;
    city: string;
    total_available_units: number;
    total_orders: number;
  }>;
  recent_orders: Array<{
    id: number;
    order_number: string;
    customer_name: string;
    warehouse_code: string;
    total_amount: number;
    status: string;
    created_at: string;
  }>;
  recent_audits: Array<{
    id: number;
    entity_type: string;
    action: string;
    details: string;
    timestamp: string;
  }>;
}

export interface LearnedAlias {
  id: number;
  distributor_id: number;
  entity_type: 'PRODUCT' | 'CUSTOMER';
  entity_id: number;
  phrase_normalized: string;
  context_customer_id?: number | null;
  source: string;
  confidence_count: number;
  status: 'ACTIVE' | 'CONFLICTING' | 'REVOKED';
  conflict_note?: string | null;
  created_at?: string | null;
  revoked_at?: string | null;
}

export interface PilotKpis {
  include_demo: boolean;
  total_sessions: number;
  routine_eligible_total: number;
  routine_automated_count: number;
  failed_eligible_count: number;
  routine_automation_rate_pct: number;
  eligible_denominator_zero: boolean;
  target_routine_automation_pct: number;
  target_benchmark_label: string;
  clarification_sessions: number;
  clarification_rate_pct: number;
  exception_sessions: number;
  exception_rate_pct: number;
  avg_processing_ms: number | null;
  channel_breakdown: Record<string, number>;
  live_tally_total: number;
  live_tally_evaluated: number;
  live_tally_synced: number;
  live_tally_failed: number;
  live_tally_sync_rate_pct: number;
  simulated_tally_count: number;
  open_incidents_count: number;
  resolved_incidents_count: number;
}

export interface IncidentReport {
  id: number;
  distributor_id: number;
  order_id?: number | null;
  session_event_id?: number | null;
  category: string;
  severity: string;
  status: 'OPEN' | 'INVESTIGATING' | 'RESOLVED' | 'DISMISSED';
  title: string;
  description: string;
  resolution_notes?: string | null;
  reported_by_id: number;
  resolved_by_id?: number | null;
  created_at?: string | null;
  updated_at?: string | null;
  resolved_at?: string | null;
}
