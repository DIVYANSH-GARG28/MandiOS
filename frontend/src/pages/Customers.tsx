import { Pagination } from '../components/Pagination';
import { usePagedCollection } from '../hooks/usePagedCollection';
import React, { useState, useCallback } from 'react';
import {
  Search, Phone, MapPin, ArrowUpRight
} from 'lucide-react';
import { fetchCustomers, fetchCustomerHistory, CustomerHistoryResponse } from '../services/api';

export const Customers: React.FC = () => {
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [selectedHistory, setSelectedHistory] = useState<CustomerHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const loadPage = useCallback((cursor: string | null, signal: AbortSignal) =>
    fetchCustomers(searchTerm, cursor, signal), [searchTerm]);
  const { items: customers, loading, error: loadError, pagination } = usePagedCollection(loadPage);

  const handleOpenHistory = (customerId: number) => {
    if (selectedHistory?.customer_id === customerId) {
      setSelectedHistory(null);
      return;
    }
    setHistoryLoading(true);
    setHistoryError(null);
    fetchCustomerHistory(customerId)
      .then(data => {
        setSelectedHistory(data);
        setHistoryLoading(false);
      })
      .catch(err => {
        setHistoryLoading(false);
        setHistoryError(err?.message || 'Failed to load customer purchase history');
      });
  };

  return (
    <div className="space-y-6">
      {(loadError || historyError) && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
          {loadError || historyError}
        </div>
      )}
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-black text-slate-900">Delhi NCR Customer Accounts</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-800">
              {customers.length} on page
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Registered electrical retail stores, lighting contractors, and wholesale trade accounts
          </p>
        </div>

        {/* Search */}
        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search dealer name, city, phone..."
            className="w-full bg-slate-50 border border-slate-200 rounded-xl pl-9 pr-3 py-2 text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
      </div>

      {/* Customers Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {loading ? (
          <div className="col-span-3 text-center py-12 text-slate-400 text-xs">
            Loading dealer registry...
          </div>
        ) : customers.length === 0 ? (
          <div className="col-span-3 text-center py-12 text-slate-400 text-xs">
            No customers match the query.
          </div>
        ) : (
          customers.map(c => {
            const limit = Number(c.credit_limit);
            const outstanding = Number(c.outstanding_balance);
            const utilization = limit > 0 ? Math.min(100, Math.round((outstanding / limit) * 100)) : 0;
            const isNearLimit = utilization >= 80;

            return (
              <div
                key={c.id}
                className={`bg-white rounded-xl border p-5 shadow-sm space-y-3 transition-all hover:shadow-md ${
                  isNearLimit ? 'border-amber-300' : 'border-slate-200'
                }`}
              >
                <div className="flex justify-between items-start">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="text-xs font-mono font-bold text-slate-400">{c.code}</span>
                      <span className={`text-[10px] font-extrabold px-1.5 py-0.5 rounded ${
                        c.tier === 'A' ? 'bg-blue-100 text-blue-700' : 'bg-slate-100 text-slate-600'
                      }`}>
                        Tier {c.tier}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-slate-900 mt-1">{c.name}</h3>
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] text-slate-400 font-bold block uppercase">Terms</span>
                    <span className="text-xs font-semibold text-slate-700">{c.payment_terms.replace('_', ' ')}</span>
                  </div>
                </div>

                <div className="space-y-1 text-xs text-slate-500">
                  <div className="flex items-center space-x-2">
                    <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span>{c.city}, {c.state}</span>
                  </div>
                  <div className="flex items-center space-x-2">
                    <Phone className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span>{c.phone}</span>
                  </div>
                  {c.gstin && (
                    <div className="text-[10px] font-mono text-slate-400">
                      GSTIN: {c.gstin}
                    </div>
                  )}
                </div>

                {/* Credit Progress Bar */}
                <div className="pt-2 border-t border-slate-100 space-y-1.5 text-xs">
                  <div className="flex justify-between items-center text-[11px]">
                    <span className="text-slate-500">Outstanding: <strong>₹{outstanding.toLocaleString('en-IN')}</strong></span>
                    <span className="text-slate-400">Limit: ₹{limit.toLocaleString('en-IN')}</span>
                  </div>
                  <div className="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
                    <div
                      className={`h-full transition-all rounded-full ${
                        utilization >= 90 ? 'bg-red-500' : utilization >= 70 ? 'bg-amber-500' : 'bg-blue-600'
                      }`}
                      style={{ width: `${utilization}%` }}
                    />
                  </div>
                  <div className="flex justify-between text-[10px]">
                    <span className={isNearLimit ? 'text-amber-700 font-bold' : 'text-slate-400'}>
                      {utilization}% credit utilized
                    </span>
                    <span className="text-slate-400">
                      Avail: ₹{Math.max(0, limit - outstanding).toLocaleString('en-IN')}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleOpenHistory(c.id)}
                    className="w-full mt-2 py-1.5 text-[11px] font-bold text-blue-700 bg-blue-50 hover:bg-blue-100 rounded-lg transition-colors flex items-center justify-center space-x-1"
                  >
                    <span>{selectedHistory?.customer_id === c.id ? 'Hide Purchase History' : 'View Purchase History'}</span>
                    <ArrowUpRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <Pagination label="Customer pages" {...pagination} />

      {/* Customer Purchase History Drawer */}
      {(historyLoading || selectedHistory) && (
        <div className="bg-white rounded-xl border border-blue-200 p-5 shadow-sm space-y-4">
          {historyLoading ? (
            <div className="text-xs text-slate-500">Loading purchase history...</div>
          ) : selectedHistory ? (
            <>
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div>
                  <h2 className="text-base font-black text-slate-900">{selectedHistory.customer_name} — Purchase History</h2>
                  <p className="text-xs text-slate-500">
                    {selectedHistory.total_orders} confirmed/active orders • Total Spend ₹{selectedHistory.total_spend.toLocaleString('en-IN')}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedHistory(null)}
                  className="text-xs font-bold text-slate-500 hover:text-slate-800"
                >
                  Close
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div>
                  <div className="font-bold text-slate-600 uppercase text-[11px] mb-2">Top Purchased SKUs</div>
                  {selectedHistory.frequent_skus.length === 0 ? (
                    <div className="text-slate-400">No historical SKUs recorded yet.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {selectedHistory.frequent_skus.map(s => (
                        <div key={s.product_id} className="flex justify-between p-2 rounded-lg bg-slate-50 border border-slate-100">
                          <div>
                            <div className="font-bold text-slate-800">{s.brand} {s.model_name}</div>
                            <div className="text-[10px] font-mono text-slate-500">{s.sku} ({s.color_cct || s.category})</div>
                          </div>
                          <div className="text-right font-bold text-blue-700">{s.total_qty} pcs</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <div className="font-bold text-slate-600 uppercase text-[11px] mb-2">Recent Orders</div>
                  {selectedHistory.recent_orders.length === 0 ? (
                    <div className="text-slate-400">No orders placed yet.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {selectedHistory.recent_orders.map(o => (
                        <div key={o.id} className="flex justify-between p-2 rounded-lg bg-slate-50 border border-slate-100">
                          <div>
                            <div className="font-bold text-slate-800 font-mono">{o.order_number}</div>
                            <div className="text-[10px] text-slate-500">{o.item_count} items • {o.status}</div>
                          </div>
                          <div className="text-right font-bold text-slate-900">₹{o.total_amount.toLocaleString('en-IN')}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : null}
        </div>
      )}
    </div>
  );
};
