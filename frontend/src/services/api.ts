import {
  DashboardStats, Order, InventoryItem, Customer, ApprovalRequest,
  TallyQueueItem, VoiceProcessResponse, OrderDraft, Warehouse, User
} from '../types';

const API_BASE = '/api/v1';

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
  return res.json();
}

export async function verifySession(token: string): Promise<{ valid: boolean; user: User; exp: number }> {
  const res = await fetch(`${API_BASE}/auth/verify`, {
    headers: { Authorization: `Bearer ${token}` }
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Session expired' }));
    throw new Error(err.detail || 'Session expired');
  }
  return res.json();
}

export async function fetchDashboardStats(): Promise<DashboardStats> {
  const res = await fetch(`${API_BASE}/dashboard/stats`);
  if (!res.ok) throw new Error('Failed to load dashboard metrics');
  return res.json();
}

export async function processVoiceInput(
  text: string,
  existingDraft?: OrderDraft,
  selectedWarehouseId?: number,
  userId: number = 1
): Promise<VoiceProcessResponse> {
  const res = await fetch(`${API_BASE}/voice/process`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      existing_draft: existingDraft,
      selected_warehouse_id: selectedWarehouseId,
      user_id: userId
    })
  });
  if (!res.ok) throw new Error('Voice processing failed');
  return res.json();
}

export async function applyClarification(
  field: string,
  value: any,
  draft: OrderDraft,
  userId: number = 1
): Promise<VoiceProcessResponse> {
  const res = await fetch(`${API_BASE}/voice/apply-clarification`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      field,
      value,
      draft,
      user_id: userId
    })
  });
  if (!res.ok) throw new Error('Failed to apply clarification');
  return res.json();
}

export async function fetchOrders(status?: string, customerId?: number, warehouseId?: number): Promise<Order[]> {
  const params = new URLSearchParams();
  if (status) params.append('status', status);
  if (customerId) params.append('customer_id', customerId.toString());
  if (warehouseId) params.append('warehouse_id', warehouseId.toString());

  const res = await fetch(`${API_BASE}/orders?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch orders');
  return res.json();
}

export async function fetchOrderById(id: number): Promise<Order> {
  const res = await fetch(`${API_BASE}/orders/${id}`);
  if (!res.ok) throw new Error(`Failed to fetch order #${id}`);
  return res.json();
}

export async function cancelOrder(id: number, userId: number = 1, reason?: string): Promise<Order> {
  const res = await fetch(`${API_BASE}/orders/${id}/cancel?user_id=${userId}`, {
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
  const res = await fetch(`${API_BASE}/orders/audit-logs?limit=${limit}`);
  if (!res.ok) throw new Error('Failed to fetch audit logs');
  return res.json();
}

export async function createOrder(
  orderPayload: {
    customer_id: number;
    warehouse_id: number;
    items: any[];
    voice_transcript?: string;
    idempotency_key?: string;
  },
  userId: number = 1
): Promise<Order> {
  const res = await fetch(`${API_BASE}/orders?user_id=${userId}`, {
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

export async function fetchInventory(warehouseId?: number, brand?: string, category?: string): Promise<InventoryItem[]> {
  const params = new URLSearchParams();
  if (warehouseId) params.append('warehouse_id', warehouseId.toString());
  if (brand) params.append('brand', brand);
  if (category) params.append('category', category);

  const res = await fetch(`${API_BASE}/inventory?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch inventory');
  return res.json();
}

export async function adjustInventory(
  productId: number,
  warehouseId: number,
  onHandDelta: number = 0,
  damagedDelta: number = 0,
  blockedDelta: number = 0
): Promise<{ success: boolean; available_stock: number }> {
  const res = await fetch(`${API_BASE}/inventory/adjust`, {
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
  if (!res.ok) throw new Error('Failed to adjust inventory');
  return res.json();
}

export async function fetchCustomers(search?: string): Promise<Customer[]> {
  const params = new URLSearchParams();
  if (search) params.append('search', search);

  const res = await fetch(`${API_BASE}/customers?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch customers');
  return res.json();
}

export async function fetchApprovals(status?: string): Promise<ApprovalRequest[]> {
  const params = new URLSearchParams();
  if (status) params.append('status', status);

  const res = await fetch(`${API_BASE}/approvals?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch approval requests');
  return res.json();
}

export async function actionApproval(
  approvalId: number,
  action: 'APPROVE' | 'REJECT',
  ownerPin: string,
  notes?: string
): Promise<{ success: boolean; status: string; order_status: string }> {
  const res = await fetch(`${API_BASE}/approvals/action`, {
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

export async function fetchTallyQueue(status?: string): Promise<TallyQueueItem[]> {
  const params = new URLSearchParams();
  if (status) params.append('status', status);

  const res = await fetch(`${API_BASE}/tally/queue?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to fetch Tally sync queue');
  return res.json();
}

export async function syncTallyEntry(queueId: number, simulateFailure: boolean = false): Promise<any> {
  const res = await fetch(`${API_BASE}/tally/sync`, {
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

export async function fetchTallyReconciliation(): Promise<any> {
  const res = await fetch(`${API_BASE}/tally/reconciliation`);
  if (!res.ok) throw new Error('Failed to fetch reconciliation metrics');
  return res.json();
}

export async function fetchWarehouses(): Promise<Warehouse[]> {
  const res = await fetch(`${API_BASE}/settings/warehouses`);
  if (!res.ok) throw new Error('Failed to fetch warehouses');
  return res.json();
}

export async function fetchDemoUsers(): Promise<User[]> {
  const res = await fetch(`${API_BASE}/settings/users`);
  if (!res.ok) throw new Error('Failed to fetch users');
  return res.json();
}
