import {
  DashboardStats, Order, InventoryItem, Customer, ApprovalRequest,
  TallyQueueItem, VoiceProcessResponse, OrderDraft, Warehouse, User
} from '../types';

const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) || '').replace(/\/$/, '') + '/api/v1';
const TOKEN_KEY = 'mandiflow_session_token';

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(cb: (() => void) | null) {
  unauthorizedHandler = cb;
}

export function getAuthToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null) {
  try {
    if (token) {
      sessionStorage.setItem(TOKEN_KEY, token);
    } else {
      sessionStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = getAuthToken();
  const headers = new Headers(init.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (
    res.status === 401 &&
    !path.startsWith('/auth/login') &&
    !path.startsWith('/auth/users') &&
    !path.startsWith('/approvals/action')
  ) {
    setAuthToken(null);
    unauthorizedHandler?.();
  }
  return res;
}

export interface CollectionPage<T> {
  items: T[];
  nextCursor: string | null;
}

function collectionPath(path: string, params: Record<string, string | number | undefined>, cursor: string | null) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') query.set(name, String(value));
  }
  if (cursor) query.set('cursor', cursor);
  const qs = query.toString();
  return qs ? `${path}?${qs}` : path;
}

async function collectionPage<T>(
  path: string,
  params: Record<string, string | number | undefined>,
  cursor: string | null,
  signal: AbortSignal,
  errorMessage: string,
): Promise<CollectionPage<T>> {
  const res = await apiFetch(collectionPath(path, params, cursor), { signal });
  if (!res.ok) throw new Error(errorMessage);
  return { items: await res.json(), nextCursor: res.headers.get('X-Next-Cursor') };
}

async function collectionCount(path: string, status: string) {
  const res = await apiFetch(collectionPath(path, {
    status, limit: 1, include_count: 'true', include_xml: path === '/tally/queue' ? 'false' : undefined,
  }, null));
  if (!res.ok) throw new Error('Failed to fetch pending count');
  return Number(res.headers.get('X-Total-Count'));
}

export function fetchPendingApprovalsCount() {
  return collectionCount('/approvals', 'PENDING');
}

export async function fetchPendingTallyCount() {
  const counts = await Promise.all([collectionCount('/tally/queue', 'PENDING'), collectionCount('/tally/queue', 'FAILED')]);
  return counts[0] + counts[1];
}

export async function fetchUserDirectory(): Promise<User[]> {
  const res = await apiFetch('/auth/users');
  if (!res.ok) return [];
  return res.json();
}

export async function loginUser(username: string, pin: string): Promise<{ success: boolean; token: string; user: User }> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, pin })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Authentication failed' }));
    throw new Error(err.detail || 'Authentication failed');
  }
  const data = await res.json();
  setAuthToken(data.token);
  return data;
}

export async function logoutUser(): Promise<void> {
  try {
    await apiFetch('/auth/logout', { method: 'POST' });
  } finally {
    setAuthToken(null);
  }
}

export async function verifySession(): Promise<{ valid: boolean; user: User }> {
  const res = await apiFetch('/auth/verify');
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Session expired' }));
    throw new Error(err.detail || 'Session expired');
  }
  return res.json();
}

export async function fetchDashboardStats(): Promise<DashboardStats> {
  const res = await apiFetch('/dashboard/stats');
  if (!res.ok) throw new Error('Failed to load dashboard metrics');
  return res.json();
}

export async function processVoiceInput(
  text: string,
  existingDraft?: OrderDraft,
  selectedWarehouseId?: number,
  options?: { audioDerived?: boolean; audioUncertain?: boolean }
): Promise<VoiceProcessResponse> {
  const res = await apiFetch('/voice/process', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      draft_id: existingDraft?.draft_id,
      expected_version: existingDraft?.draft_id ? existingDraft.version : undefined,
      existing_draft: existingDraft,
      selected_warehouse_id: selectedWarehouseId,
      audio_derived: options?.audioDerived ?? false,
      audio_uncertain: options?.audioUncertain ?? false,
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Voice processing failed' }));
    throw new Error(err.detail || 'Voice processing failed');
  }
  return res.json();
}

export async function applyClarification(
  field: string,
  value: unknown,
  draft: OrderDraft,
  itemIndex?: number
): Promise<VoiceProcessResponse> {
  const res = await apiFetch('/voice/apply-clarification', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      field,
      value,
      draft,
      item_index: itemIndex,
      expected_version: draft.draft_id ? draft.version : undefined,
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to apply clarification' }));
    throw new Error(err.detail || 'Failed to apply clarification');
  }
  return res.json();
}

export async function fetchCurrentDraft(): Promise<VoiceProcessResponse | null> {
  const res = await apiFetch('/voice/drafts/current');
  if (!res.ok) return null;
  return res.json();
}

export async function patchDraftItem(
  draftId: string,
  lineIndex: number,
  quantity: number,
  packUnits: string = 'PCS',
  expectedVersion?: number
): Promise<VoiceProcessResponse> {
  const res = await apiFetch(`/voice/drafts/${draftId}/items/${lineIndex}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      quantity,
      pack_units: packUnits,
      expected_version: expectedVersion,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update draft item' }));
    throw new Error(err.detail || 'Failed to update draft item');
  }
  return res.json();
}

export async function verifyDraftItemQuantity(
  draftId: string,
  lineIndex: number,
  expectedVersion?: number,
  quantity?: number,
  packUnits?: string
): Promise<VoiceProcessResponse> {
  const res = await apiFetch(`/voice/drafts/${draftId}/items/${lineIndex}/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      expected_version: expectedVersion,
      quantity,
      pack_units: packUnits,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to verify draft item quantity' }));
    throw new Error(err.detail || 'Failed to verify draft item quantity');
  }
  return res.json();
}

export async function deleteDraftItem(
  draftId: string,
  lineIndex: number,
  expectedVersion?: number
): Promise<VoiceProcessResponse> {
  const q = expectedVersion !== undefined ? `?expected_version=${expectedVersion}` : '';
  const res = await apiFetch(`/voice/drafts/${draftId}/items/${lineIndex}${q}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to remove draft item' }));
    throw new Error(err.detail || 'Failed to remove draft item');
  }
  return res.json();
}

export async function cancelServerDraft(draftId: string): Promise<void> {
  await apiFetch(`/voice/drafts/${draftId}`, { method: 'DELETE' });
}

export interface TranscribeAudioResponse {
  transcript: string;
  language: string;
  confidence: number;
  vad_speech_ratio: number;
  duration_ms: number;
  engine_latency_ms: number;
  provider: string;
  no_speech: boolean;
  retention_deleted: boolean;
  avg_logprob?: number | null;
  detected_numbers?: string[];
  requires_numeric_confirmation?: boolean;
  uncertainty_reasons?: string[];
}

export async function transcribeAudioBlob(file: Blob, filename: string = 'recording.wav', language: string = 'auto'): Promise<TranscribeAudioResponse> {
  const formData = new FormData();
  formData.append('file', file, filename);
  formData.append('language', language);
  const res = await apiFetch('/voice/transcribe', {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Audio transcription failed' }));
    throw new Error(err.detail || 'Audio transcription failed');
  }
  return res.json();
}

export async function submitWhatsAppIntake(
  text: string,
  draftId?: string,
  selectedWarehouseId?: number
): Promise<{ intake_event_id: string; channel: string; voice_response: VoiceProcessResponse }> {
  const res = await apiFetch('/intake/whatsapp-text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, draft_id: draftId, selected_warehouse_id: selectedWarehouseId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'WhatsApp intake failed' }));
    throw new Error(err.detail || 'WhatsApp intake failed');
  }
  return res.json();
}

export async function submitSlipOcrIntake(
  file: File,
  draftId?: string,
  selectedWarehouseId?: number
): Promise<{
  intake_event_id: string;
  channel: string;
  ocr: { extracted_text: string; mean_confidence: number; uncertain_fields: Array<{ line?: number; text?: string; reason: string; detail?: string }> };
  voice_response: VoiceProcessResponse;
}> {
  const formData = new FormData();
  formData.append('file', file, file.name);
  if (draftId) formData.append('draft_id', draftId);
  if (selectedWarehouseId) formData.append('selected_warehouse_id', String(selectedWarehouseId));
  const res = await apiFetch('/intake/slip-ocr', { method: 'POST', body: formData });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Slip OCR intake failed' }));
    throw new Error(err.detail || 'Slip OCR intake failed');
  }
  return res.json();
}

export function fetchOrders(
  options: { status?: string; customer_id?: number; warehouse_id?: number; search?: string },
  cursor: string | null, signal: AbortSignal,
) {
  return collectionPage<Order>('/orders', options, cursor, signal, 'Failed to fetch orders');
}

export async function fetchOrderById(id: number): Promise<Order> {
  const res = await apiFetch(`/orders/${id}`);
  if (!res.ok) throw new Error(`Failed to fetch order #${id}`);
  return res.json();
}

export async function cancelOrder(id: number, reason?: string): Promise<Order> {
  const res = await apiFetch(`/orders/${id}/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to cancel order' }));
    throw new Error(err.detail || 'Failed to cancel order');
  }
  return res.json();
}

export async function fetchAuditLogs(limit: number = 50): Promise<any[]> {
  const res = await apiFetch(`/orders/audit-logs?limit=${limit}`);
  if (!res.ok) throw new Error('Failed to fetch audit logs');
  return res.json();
}

export async function createOrder(orderPayload: {
  customer_id: number;
  warehouse_id: number;
  items: any[];
  voice_transcript?: string;
  idempotency_key?: string;
}): Promise<Order> {
  const res = await apiFetch('/orders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(orderPayload)
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create order' }));
    throw new Error(err.detail || 'Failed to create order');
  }
  return res.json();
}

export function fetchInventory(
  options: { warehouse_id?: number; brand?: string; category?: string; search?: string },
  cursor: string | null, signal: AbortSignal,
) {
  return collectionPage<InventoryItem>('/inventory', { ...options, limit: 40 }, cursor, signal, 'Failed to fetch inventory');
}

export async function adjustInventory(
  productId: number,
  warehouseId: number,
  onHandDelta: number = 0,
  damagedDelta: number = 0,
  blockedDelta: number = 0
): Promise<{ success: boolean; available_stock: number }> {
  const res = await apiFetch('/inventory/adjust', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      product_id: productId,
      warehouse_id: warehouseId,
      on_hand_delta: onHandDelta,
      damaged_delta: damagedDelta,
      blocked_delta: blockedDelta
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to adjust inventory' }));
    throw new Error(err.detail || 'Failed to adjust inventory');
  }
  return res.json();
}

export function fetchCustomers(search: string, cursor: string | null, signal: AbortSignal) {
  return collectionPage<Customer>('/customers', { search }, cursor, signal, 'Failed to fetch customers');
}

export interface CustomerHistoryResponse {
  customer_id: number;
  customer_name: string;
  total_orders: number;
  total_spend: number;
  frequent_skus: Array<{
    product_id: number;
    sku: string;
    brand: string;
    model_name: string;
    category: string;
    wattage?: number;
    color_cct?: string;
    base_price: number;
    total_qty: number;
    order_count: number;
    last_ordered_at?: string;
  }>;
  recent_orders: Array<{
    id: number;
    order_number: string;
    status: string;
    total_amount: number;
    created_at?: string;
    item_count: number;
  }>;
}

export async function fetchCustomerHistory(customerId: number): Promise<CustomerHistoryResponse> {
  const res = await apiFetch(`/customers/${customerId}/history`);
  if (!res.ok) throw new Error('Failed to fetch customer purchase history');
  return res.json();
}

export function fetchApprovals(cursor: string | null, signal: AbortSignal) {
  return collectionPage<ApprovalRequest>('/approvals', {}, cursor, signal, 'Failed to fetch approval requests');
}

export async function actionApproval(
  approvalId: number,
  action: 'APPROVE' | 'REJECT',
  ownerPin: string,
  notes?: string
): Promise<{ success: boolean; status: string; order_status: string }> {
  const res = await apiFetch('/approvals/action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      approval_id: approvalId,
      action,
      owner_pin: ownerPin,
      notes
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Approval action failed' }));
    throw new Error(err.detail || 'Approval action failed');
  }
  return res.json();
}

export function fetchTallyQueue(cursor: string | null, signal: AbortSignal) {
  return collectionPage<TallyQueueItem>('/tally/queue', { include_xml: 'false' }, cursor, signal, 'Failed to fetch Tally sync queue');
}

export async function syncTallyEntry(queueId: number, simulateFailure: boolean = false): Promise<any> {
  const res = await apiFetch('/tally/sync', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      queue_id: queueId,
      simulate_failure: simulateFailure
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Tally sync failed' }));
    throw new Error(err.detail || 'Tally sync failed');
  }
  return res.json();
}

export interface TallyDiscrepancy {
  order_number: string;
  issue: string;
}

export interface TallyReconciliation {
  total_queued: number;
  synced: number;
  failed: number;
  sync_health_percentage: number;
  discrepancies: TallyDiscrepancy[];
}

export async function fetchTallyReconciliation(cursor: string | null, signal: AbortSignal) {
  const res = await apiFetch(collectionPath('/tally/reconciliation', { limit: 10 }, cursor), { signal });
  if (!res.ok) throw new Error('Failed to fetch Tally reconciliation');
  const summary: TallyReconciliation = await res.json();
  return { summary, items: summary.discrepancies, nextCursor: res.headers.get('X-Next-Cursor') };
}

export async function retryDueTallyEntries(maxItems: number = 20): Promise<any> {
  const res = await apiFetch(`/tally/retry-due?max_items=${maxItems}`, { method: 'POST' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Retry sweep failed' }));
    throw new Error(err.detail || 'Retry sweep failed');
  }
  return res.json();
}

export async function reconcileUnknownTallyItem(
  queueId: number,
  action: 'MARK_SYNCED_IN_TALLY' | 'RESET_TO_PENDING',
  voucherGuid?: string
): Promise<any> {
  const res = await apiFetch('/tally/reconcile-unknown', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ queue_id: queueId, action, voucher_guid: voucherGuid }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Reconciliation failed' }));
    throw new Error(err.detail || 'Reconciliation failed');
  }
  return res.json();
}

export async function fetchTallyXml(queueId: number): Promise<Response> {
  const res = await apiFetch(`/tally/queue/${queueId}/xml`);
  if (!res.ok) throw new Error('Failed to load Tally XML');
  return res;
}

export async function downloadTallyXml(queueId: number, orderNumber?: string): Promise<void> {
  const res = await fetchTallyXml(queueId);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${orderNumber || `tally-queue-${queueId}`}.xml`;
  a.click();
  URL.revokeObjectURL(url);
}

export async function fetchWarehouses(): Promise<Warehouse[]> {
  const res = await apiFetch('/settings/warehouses');
  if (!res.ok) throw new Error('Failed to fetch warehouses');
  return res.json();
}

export async function fetchDemoUsers(): Promise<User[]> {
  const res = await apiFetch('/settings/users');
  if (!res.ok) throw new Error('Failed to fetch users');
  return res.json();
}

export async function fetchBusinessRules(): Promise<import('../types').BusinessRule> {
  const res = await apiFetch('/settings/business-rules');
  if (!res.ok) throw new Error('Failed to fetch business rules');
  return res.json();
}

export async function updateBusinessRules(payload: Omit<import('../types').BusinessRule, 'id' | 'distributor_id' | 'version'>): Promise<import('../types').BusinessRule> {
  const res = await apiFetch('/settings/business-rules', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update business rules' }));
    throw new Error(err.detail || 'Failed to update business rules');
  }
  return res.json();
}

export async function fetchOnboardingStatus(): Promise<any> {
  const res = await apiFetch('/onboarding/status');
  if (!res.ok) throw new Error('Failed to fetch onboarding status');
  return res.json();
}

export async function uploadOnboardingCsv(endpoint: string, file: File): Promise<any> {
  const formData = new FormData();
  formData.append('file', file);
  const res = await apiFetch(`/onboarding/import/${endpoint}`, { method: 'POST', body: formData });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || 'Upload failed');
  }
  return res.json();
}

export async function loadSampleCatalog(): Promise<any> {
  const res = await apiFetch('/onboarding/load-sample-catalog', { method: 'POST' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to load sample data' }));
    throw new Error(err.detail || 'Failed to load sample data');
  }
  return res.json();
}

export async function resetDemoDatabase(): Promise<any> {
  const res = await apiFetch('/onboarding/reset-to-empty', { method: 'POST' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Reset failed' }));
    throw new Error(err.detail || 'Reset failed');
  }
  return res.json();
}

export async function downloadCsvTemplate(filename: string): Promise<void> {
  const res = await apiFetch(`/onboarding/templates/${filename}`);
  if (!res.ok) throw new Error('Template download failed');
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function fetchLearnedAliases(cursor: string | null, signal: AbortSignal) {
  return collectionPage<import('../types').LearnedAlias>('/learning/aliases', { limit: 12 }, cursor, signal, 'Failed to fetch learned aliases');
}

export async function createLearnedAlias(payload: {
  entity_type: 'PRODUCT' | 'CUSTOMER';
  entity_id: number;
  phrase: string;
  context_customer_id?: number | null;
  source?: string;
}): Promise<import('../types').LearnedAlias> {
  const res = await apiFetch('/learning/aliases', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create alias' }));
    throw new Error(err.detail || 'Failed to create alias');
  }
  return res.json();
}

export async function revokeLearnedAlias(aliasId: number): Promise<void> {
  const res = await apiFetch(`/learning/aliases/${aliasId}/revoke`, { method: 'POST' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to revoke alias' }));
    throw new Error(err.detail || 'Failed to revoke alias');
  }
}

export async function fetchPilotKpis(includeDemo: boolean = false): Promise<import('../types').PilotKpis> {
  const res = await apiFetch(`/telemetry/kpis?include_demo=${includeDemo}`);
  if (!res.ok) throw new Error('Failed to fetch pilot KPIs');
  return res.json();
}

export async function downloadPilotTelemetryExport(format: 'csv' | 'json', includeDemo: boolean = false): Promise<void> {
  const res = await apiFetch(`/telemetry/export?format=${format}&include_demo=${includeDemo}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Export failed' }));
    throw new Error(err.detail || 'Export failed');
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = format === 'csv' ? 'mandiflow_pilot_telemetry.csv' : 'mandiflow_pilot_kpis.json';
  a.click();
  URL.revokeObjectURL(url);
}

export function fetchIncidents(cursor: string | null, signal: AbortSignal) {
  return collectionPage<import('../types').IncidentReport>('/telemetry/incidents', { limit: 8 }, cursor, signal, 'Failed to fetch incidents');
}

export async function createIncident(payload: {
  order_id?: number;
  category: string;
  severity: string;
  title: string;
  description: string;
}): Promise<import('../types').IncidentReport> {
  const res = await apiFetch('/telemetry/incidents', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to submit incident' }));
    throw new Error(err.detail || 'Failed to submit incident');
  }
  return res.json();
}

export async function updateIncidentStatus(
  incidentId: number,
  status: string,
  resolutionNotes?: string
): Promise<import('../types').IncidentReport> {
  const res = await apiFetch(`/telemetry/incidents/${incidentId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status, resolution_notes: resolutionNotes }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update incident' }));
    throw new Error(err.detail || 'Failed to update incident');
  }
  return res.json();
}
