import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';
import { SpeechManager } from '../services/speech';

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

describe('MandiFlow OS — Auth, 8-Screen Architecture & Confirmation Safety', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('requires PIN login, enforces authenticated role switching, preserves 8 screens, and blocks speech-only commits', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/auth/users')) return new Response(JSON.stringify(mockUsers), { status: 200 });
      if (url.includes('/auth/login')) {
        const body = JSON.parse(String(init?.body || '{}'));
        const user = mockUsers.find(u => u.username === body.username);
        if (!user) return new Response(JSON.stringify({ detail: 'Invalid' }), { status: 401 });
        return new Response(JSON.stringify({ success: true, token: `tok-${user.role}`, user }), { status: 200 });
      }
      if (url.includes('/auth/verify')) {
        return new Response(JSON.stringify({ valid: true, user: mockUsers[0] }), { status: 200 });
      }
      if (url.includes('/settings/warehouses')) return new Response(JSON.stringify(mockWarehouses), { status: 200 });
      if (url.includes('/settings/users')) return new Response(JSON.stringify(mockUsers), { status: 200 });
      if (url.includes('/approvals')) return new Response(JSON.stringify([]), { status: 200 });
      if (url.includes('/tally/queue')) return new Response(JSON.stringify([]), { status: 200 });
      if (url.includes('/dashboard/stats')) return new Response(JSON.stringify(mockStats), { status: 200 });
      if (url.includes('/voice/drafts/current')) return new Response('null', { status: 200 });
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

    // 1. Login modal appears first when unauthenticated
    await waitFor(() => {
      expect(screen.getByText('MandiFlow OS Sign In')).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText(/Security PIN/i), 'testpin');
    await user.click(screen.getByRole('button', { name: /Authenticate & Continue/i }));

    await waitFor(() => {
      expect(screen.getByText('MandiFlow OS Terminal')).toBeInTheDocument();
    });

    // 2. Operator role does not see Owner-only Approvals tab until authenticated as Owner
    expect(screen.queryByRole('button', { name: /Approvals/i })).not.toBeInTheDocument();

    await user.click(screen.getByTitle('Switch authenticated role'));
    await waitFor(() => {
      expect(screen.getByText('MandiFlow OS Sign In')).toBeInTheDocument();
    });
    await user.selectOptions(screen.getByLabelText(/Select Account/i), 'owner');
    await user.type(screen.getByLabelText(/Security PIN/i), 'ownerpin');
    await user.click(screen.getByRole('button', { name: /Authenticate & Continue/i }));

    await waitFor(() => {
      expect(screen.getAllByRole('button', { name: /Approvals/i }).length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByRole('button', { name: /Tally Sync/i }).length).toBeGreaterThanOrEqual(1);
    });

    // 3. Navigate to Voice Workspace and verify speech-only confirm safety
    await user.click(screen.getAllByRole('button', { name: /Naya Order/i })[0]);
    await waitFor(() => {
      expect(screen.getByText('Delhi NCR Counter Sales Execution')).toBeInTheDocument();
    });

    const input = screen.getByPlaceholderText(/Hinglish mein type karein/i);
    await user.type(input, 'Sharma Traders ke liye 50 Philips 18 watt cool white panels');
    await user.click(screen.getByRole('button', { name: /Send/i }));

    await waitFor(() => {
      expect(screen.getByText('STATE: VALIDATED')).toBeInTheDocument();
    });

    await user.type(input, 'Haan, confirm karo');
    await user.click(screen.getByRole('button', { name: /Send/i }));

    await waitFor(() => {
      expect(screen.getByText('STATE: REVIEW')).toBeInTheDocument();
    });

    const orderPosts = fetchMock.mock.calls.filter(
      ([u, init]) => String(u).includes('/api/v1/orders') && init?.method === 'POST'
    );
    expect(orderPosts).toHaveLength(0);
  }, 15000);

  it('supports multi-item persistent draft recovery, per-line qty adjustment, and line removal', async () => {
    let itemsState = [
      {
        product_id: 1,
        sku: 'PHIL-18W-CW-PNL',
        brand: 'Philips',
        wattage: 18,
        color_cct: 'Cool White',
        quantity: 10,
        pack_units: 'PCS',
        unit_price: 240,
        total_price: 2400,
        gst_amount: 432,
        resolved: true,
      },
      {
        product_id: 2,
        sku: 'HAVL-36W-CW-BAT',
        brand: 'Havells',
        wattage: 36,
        color_cct: 'Cool White',
        quantity: 20,
        pack_units: 'PCS',
        unit_price: 290,
        total_price: 5800,
        gst_amount: 1044,
        resolved: true,
      },
    ];
    const buildResp = (step = 'VALIDATED') => ({
      step,
      speech_response: 'Draft ready hai.',
      transcript: '',
      normalized_text: '',
      intent: 'CREATE_ORDER',
      draft: {
        draft_id: 'draft-multi-1',
        version: 1,
        customer_id: 1,
        customer_name: 'Sharma Traders',
        warehouse_id: 1,
        warehouse_name: 'Bawana Industrial Godown',
        warehouse_code: 'BAWANA',
        items: itemsState,
        subtotal: itemsState.reduce((acc, it) => acc + it.total_price, 0),
        gst_amount: itemsState.reduce((acc, it) => acc + it.gst_amount, 0),
        total_amount: itemsState.reduce((acc, it) => acc + it.total_price + it.gst_amount, 0),
        status: 'VALIDATED',
      },
      clarifications: [],
      validation_passed: true,
      validation_messages: ['Stock verified'],
      can_confirm: true,
      requires_approval: false,
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/auth/users')) return new Response(JSON.stringify(mockUsers), { status: 200 });
      if (url.includes('/auth/login')) {
        return new Response(JSON.stringify({ success: true, token: 'tok-op', user: mockUsers[0] }), { status: 200 });
      }
      if (url.includes('/auth/verify')) {
        return new Response(JSON.stringify({ valid: true, user: mockUsers[0] }), { status: 200 });
      }
      if (url.includes('/settings/warehouses')) return new Response(JSON.stringify(mockWarehouses), { status: 200 });
      if (url.includes('/settings/users')) return new Response(JSON.stringify(mockUsers), { status: 200 });
      if (url.includes('/dashboard/stats')) return new Response(JSON.stringify(mockStats), { status: 200 });
      if (url.includes('/voice/drafts/current')) return new Response(JSON.stringify(buildResp()), { status: 200 });
      if (url.includes('/voice/drafts/draft-multi-1/items/0') && init?.method === 'PATCH') {
        itemsState = [
          { ...itemsState[0], quantity: 15, total_price: 3600, gst_amount: 648 },
          itemsState[1],
        ];
        return new Response(JSON.stringify(buildResp()), { status: 200 });
      }
      if (url.includes('/voice/drafts/draft-multi-1/items/1') && init?.method === 'DELETE') {
        itemsState = [itemsState[0]];
        return new Response(JSON.stringify(buildResp()), { status: 200 });
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });

    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => expect(screen.getByText('MandiFlow OS Sign In')).toBeInTheDocument());
    await user.type(screen.getByLabelText(/Security PIN/i), 'testpin');
    await user.click(screen.getByRole('button', { name: /Authenticate & Continue/i }));
    await waitFor(() => expect(screen.getByText('MandiFlow OS Terminal')).toBeInTheDocument());

    await user.click(screen.getAllByRole('button', { name: /Naya Order/i })[0]);
    await waitFor(() => {
      expect(screen.getByText('PHIL-18W-CW-PNL')).toBeInTheDocument();
      expect(screen.getByText('HAVL-36W-CW-BAT')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'Increase quantity line 1' }));
    await waitFor(() => {
      expect(screen.getByText('15 PCS')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'Remove line 2' }));
    await waitFor(() => {
      expect(screen.queryByText('HAVL-36W-CW-BAT')).not.toBeInTheDocument();
      expect(screen.getByText('PHIL-18W-CW-PNL')).toBeInTheDocument();
    });
  });

  it('enforces mutual recording/TTS lock in SpeechManager', () => {
    const cancelSpy = vi.spyOn(window.speechSynthesis, 'cancel');
    const speakSpy = vi.spyOn(window.speechSynthesis, 'speak');
    const fakeRecStart = vi.fn();
    const fakeRecStop = vi.fn();
    (window as any).SpeechRecognition = class {
      continuous = false;
      interimResults = false;
      lang = '';
      start = fakeRecStart;
      stop = fakeRecStop;
    };

    const mgr = new SpeechManager();
    mgr.speak('Namaste');
    expect(mgr.getIsSpeaking()).toBe(true);
    expect(speakSpy).toHaveBeenCalledTimes(1);

    // Starting microphone while speaking must cancel active TTS first
    const started = mgr.startListening();
    expect(started).toBe(true);
    expect(mgr.getIsSpeaking()).toBe(false);
    expect(mgr.getIsListening()).toBe(true);
    expect(cancelSpy).toHaveBeenCalled();

    // Calling speak while listening must stop listening first
    mgr.speak('Stopped listening');
    expect(mgr.getIsListening()).toBe(false);
    expect(fakeRecStop).toHaveBeenCalledTimes(1);

    delete (window as any).SpeechRecognition;
  });
});
