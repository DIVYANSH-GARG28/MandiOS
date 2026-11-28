import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';

const mockUsers = [
  { id: 1, username: 'operator', full_name: 'Rajesh Kumar', role: 'operator', is_active: true },
  { id: 2, username: 'owner', full_name: 'Ramesh Sharma', role: 'owner', is_active: true },
  { id: 3, username: 'accountant', full_name: 'Sunita Verma', role: 'accountant', is_active: true },
];

const mockWarehouses = [
  { id: 1, code: 'BAWANA', name: 'Bawana Industrial Godown', city: 'North Delhi', address: 'Plot 104', is_active: true },
];

const mockStats = {
  today_orders_count: 1,
  total_orders_count: 1,
  today_revenue: 14160,
  total_revenue: 14160,
  pending_approvals_count: 0,
  pending_tally_count: 0,
  failed_tally_count: 0,
  low_stock_count: 0,
  low_stock_items: [],
  warehouse_stats: [{ id: 1, code: 'BAWANA', name: 'Bawana Industrial Godown', city: 'North Delhi', total_available_units: 1000, total_orders: 1 }],
  recent_orders: [],
  recent_audits: [],
};

describe('MandiFlow OS — 8-Screen Architecture & Confirmation Safety', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('preserves the eight-screen navigation and prevents spoken confirmation from auto-committing orders', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/settings/warehouses')) return new Response(JSON.stringify(mockWarehouses), { status: 200 });
      if (url.includes('/settings/users')) return new Response(JSON.stringify(mockUsers), { status: 200 });
      if (url.includes('/approvals')) return new Response(JSON.stringify([]), { status: 200 });
      if (url.includes('/tally/queue')) return new Response(JSON.stringify([]), { status: 200 });
      if (url.includes('/dashboard/stats')) return new Response(JSON.stringify(mockStats), { status: 200 });
      if (url.includes('/voice/process')) {
        const body = JSON.parse(String(init?.body || '{}'));
        if (String(body.text).toLowerCase().includes('confirm')) {
          return new Response(JSON.stringify({
            step: 'REVIEW',
            speech_response: "Review complete hai. Screen par 'Confirm Order' button click karein.",
            transcript: body.text,
            normalized_text: 'haan confirm karo',
            intent: 'CONFIRM_INTENT',
            draft: body.existing_draft,
            clarifications: [],
            validation_passed: true,
            validation_messages: ['Ready'],
            can_confirm: true,
            requires_approval: false,
          }), { status: 200 });
        }
        return new Response(JSON.stringify({
          step: 'VALIDATED',
          speech_response: '50 pieces available hain. Credit verified hai.',
          transcript: body.text,
          normalized_text: body.text,
          intent: 'CREATE_ORDER',
          draft: {
            customer_id: 1,
            customer_name: 'Sharma Traders',
            warehouse_id: 1,
            warehouse_name: 'Bawana Industrial Godown',
            warehouse_code: 'BAWANA',
            items: [{
              product_id: 1,
              sku: 'PHIL-18W-CW-PNL',
              brand: 'Philips',
              wattage: 18,
              color_cct: 'Cool White',
              quantity: 50,
              pack_units: 'PCS',
              unit_price: 240,
              total_price: 12000,
              gst_amount: 2160,
              resolved: true,
            }],
            subtotal: 12000,
            gst_amount: 2160,
            total_amount: 14160,
            status: 'DRAFT',
          },
          clarifications: [],
          validation_passed: true,
          validation_messages: ['Stock verified', 'Credit check passed'],
          can_confirm: true,
          requires_approval: false,
        }), { status: 200 });
      }
      if (url.includes('/orders') && init?.method === 'POST') {
        throw new Error('Speech alone must never POST /orders!');
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    vi.stubGlobal('fetch', fetchMock);

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('MandiFlow OS Terminal')).toBeInTheDocument();
    });

    // Verify operator-visible screens in nav (desktop + mobile render nav buttons)
    expect(screen.getAllByRole('button', { name: /Dashboard/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Naya Order/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Mere Orders/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Inventory/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Customers/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Settings/i }).length).toBeGreaterThanOrEqual(1);

    // Switch role to Owner to verify Approvals & Tally Sync screens are present (8 screens total)
    const selects = screen.getAllByRole('combobox');
    await user.selectOptions(selects[2], '2');
    expect(screen.getAllByRole('button', { name: /Approvals/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('button', { name: /Tally Sync/i }).length).toBeGreaterThanOrEqual(1);

    // Navigate to Voice Workspace
    await user.click(screen.getAllByRole('button', { name: /Naya Order/i })[0]);
    await waitFor(() => {
      expect(screen.getByText('Delhi NCR Counter Sales Execution')).toBeInTheDocument();
    });

    // Type order instruction and submit
    const input = screen.getByPlaceholderText(/Hinglish mein type karein/i);
    await user.type(input, 'Sharma Traders ke liye 50 Philips 18 watt cool white panels');
    await user.click(screen.getByRole('button', { name: /Send/i }));

    await waitFor(() => {
      expect(screen.getByText('STATE: VALIDATED')).toBeInTheDocument();
    });

    // Speak/type "Haan, confirm karo" -> moves to REVIEW without calling POST /orders
    await user.type(input, 'Haan, confirm karo');
    await user.click(screen.getByRole('button', { name: /Send/i }));

    await waitFor(() => {
      expect(screen.getByText('STATE: REVIEW')).toBeInTheDocument();
    });

    const orderPosts = fetchMock.mock.calls.filter(
      ([u, init]) => String(u).includes('/api/v1/orders') && init?.method === 'POST'
    );
    expect(orderPosts).toHaveLength(0);
  });
});
