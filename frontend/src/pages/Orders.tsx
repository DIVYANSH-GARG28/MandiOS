import React, { useState, useEffect, useCallback } from 'react';
import {
  Search, Eye, RefreshCw, X, History, AlertTriangle
} from 'lucide-react';
import { IncidentReport, Order, User } from '../types';
import { fetchOrders, cancelOrder, fetchAuditLogs, fetchIncidents, createIncident, updateIncidentStatus } from '../services/api';

interface OrdersProps {
  currentUser: User;
  onOrdersUpdated?: () => void;
}

export const Orders: React.FC<OrdersProps> = ({ currentUser, onOrdersUpdated }) => {
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [showAuditModal, setShowAuditModal] = useState<boolean>(false);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [incidents, setIncidents] = useState<IncidentReport[]>([]);
  const [incidentTitle, setIncidentTitle] = useState<string>('');
  const [incidentDesc, setIncidentDesc] = useState<string>('');
  const [incidentCategory, setIncidentCategory] = useState<string>('WRONG_SKU');
  const [incidentOrderId, setIncidentOrderId] = useState<string>('');
  const [incidentMsg, setIncidentMsg] = useState<string | null>(null);

  const loadOrders = useCallback(() => {
    fetchOrders(statusFilter === 'ALL' ? undefined : statusFilter)
      .then(data => {
        setOrders(data);
        setCancelError(null);
        setLoading(false);
      })
      .catch(err => {
        setCancelError(err?.message || 'Failed to load orders');
        setLoading(false);
      });
  }, [statusFilter]);

  const loadIncidents = useCallback(() => {
    fetchIncidents()
      .then(rows => setIncidents(rows))
      .catch(err => setIncidentMsg(err?.message || 'Failed to load incidents'));
  }, []);

  useEffect(() => {
    fetchOrders(statusFilter === 'ALL' ? undefined : statusFilter)
      .then(data => {
        setOrders(data);
        setCancelError(null);
        setLoading(false);
      })
      .catch(err => {
        setCancelError(err?.message || 'Failed to load orders');
        setLoading(false);
      });
    fetchIncidents()
      .then(rows => setIncidents(rows))
      .catch(() => {});
  }, [statusFilter]);

  const handleReportIncident = async (e: React.FormEvent) => {
    e.preventDefault();
    setIncidentMsg(null);
    if (!incidentTitle.trim() || !incidentDesc.trim()) {
      setIncidentMsg('Provide incident title and details.');
      return;
    }
    try {
      await createIncident({
        order_id: incidentOrderId ? Number(incidentOrderId) : undefined,
        category: incidentCategory,
        severity: 'MEDIUM',
        title: incidentTitle.trim(),
        description: incidentDesc.trim(),
      });
      setIncidentTitle('');
      setIncidentDesc('');
      setIncidentOrderId('');
      setIncidentMsg('Incident logged to immutable audit trail.');
      loadIncidents();
    } catch (err: any) {
      setIncidentMsg(err.message || 'Failed to log incident');
    }
  };

  const handleTransitionIncident = async (incidentId: number, status: 'INVESTIGATING' | 'RESOLVED') => {
    try {
      await updateIncidentStatus(incidentId, status, `Updated by ${currentUser.full_name}`);
      loadIncidents();
    } catch (err: any) {
      setIncidentMsg(err.message || 'Failed to update incident');
    }
  };

  const handleCancelOrder = async (orderId: number) => {
    setCancelError(null);
    try {
      const updated = await cancelOrder(orderId, `Cancelled by ${currentUser.full_name}`);
      setSelectedOrder(updated);
      loadOrders();
      onOrdersUpdated?.();
    } catch (err: any) {
      setCancelError(err.message || 'Failed to cancel order');
    }
  };

  const handleOpenAudit = async () => {
    try {
      const logs = await fetchAuditLogs(50);
      setAuditLogs(logs);
      setShowAuditModal(true);
    } catch (err: any) {
      setCancelError(err?.message || 'Failed to load audit logs');
    }
  };

  const filteredOrders = orders.filter(o =>
    o.order_number.toLowerCase().includes(searchTerm.toLowerCase()) ||
    o.customer_name.toLowerCase().includes(searchTerm.toLowerCase())
  );

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-black text-slate-900">Sales Orders Register</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-800">
              {filteredOrders.length} Orders
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Official Sales Order documents with atomic stock reservations (Distinct from Tax Invoices)
          </p>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
          {/* Status Filter */}
          <div className="flex flex-wrap items-center gap-1 bg-slate-100 p-1 rounded-lg text-xs font-bold">
            {['ALL', 'CONFIRMED', 'PENDING_APPROVAL', 'SYNCED', 'CANCELLED'].map(s => (
              <button
                key={s}
                onClick={() => setStatusFilter(s)}
                className={`px-2.5 py-1.5 rounded-md transition-all ${
                  statusFilter === s ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {s}
              </button>
            ))}
          </div>

          {(currentUser.role === 'owner' || currentUser.role === 'accountant') && (
            <button
              onClick={handleOpenAudit}
              className="px-3 py-2 border border-slate-200 rounded-lg hover:bg-slate-50 text-slate-700 text-xs font-bold flex items-center space-x-1 transition-colors"
            >
              <History className="w-3.5 h-3.5 text-blue-600" />
              <span>Audit History</span>
            </button>
          )}

          <button
            onClick={loadOrders}
            className="p-2 border border-slate-200 rounded-lg hover:bg-slate-50 text-slate-600 transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Search Bar */}
      <div className="relative">
        <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
        <input
          type="text"
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="Search by order number (SO-2026-...) or customer name..."
          className="w-full bg-white border border-slate-200 rounded-xl pl-10 pr-4 py-2.5 text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
        />
      </div>

      {cancelError && !selectedOrder && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
          {cancelError}
        </div>
      )}

      {/* Orders List: Mobile Cards + Desktop Table */}
      <div className="md:hidden space-y-3">
        {loading ? (
          <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-xs text-slate-400">Loading orders...</div>
        ) : filteredOrders.length === 0 ? (
          <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-xs text-slate-400">No matching orders found.</div>
        ) : (
          filteredOrders.map(o => (
            <div key={o.id} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-black text-slate-900 font-mono">{o.order_number}</span>
                <span className="font-black text-slate-900">₹{o.total_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="text-slate-700 font-bold">{o.customer_name} &bull; {o.warehouse_name}</div>
              <div className="flex items-center justify-between pt-1">
                <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-slate-100 text-slate-700">{o.status}</span>
                <button
                  onClick={() => setSelectedOrder(o)}
                  className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 font-bold rounded-lg text-xs"
                >
                  View
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Desktop Orders Table */}
      <div className="hidden md:block bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase font-bold text-[11px]">
              <tr>
                <th className="py-3.5 px-4">Order #</th>
                <th className="py-3.5 px-4">Customer</th>
                <th className="py-3.5 px-4">Godown</th>
                <th className="py-3.5 px-4">Amount</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-4">Tally Sync</th>
                <th className="py-3.5 px-4">Date & Time</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-slate-400">Loading orders...</td>
                </tr>
              ) : filteredOrders.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-slate-400">No matching orders found.</td>
                </tr>
              ) : (
                filteredOrders.map(o => (
                  <tr key={o.id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="py-3.5 px-4 font-bold text-slate-900 font-mono">
                      {o.order_number}
                    </td>
                    <td className="py-3.5 px-4">
                      <div className="font-bold text-slate-900">{o.customer_name}</div>
                      <div className="text-[10px] text-slate-400 font-medium">B2B Dealer</div>
                    </td>
                    <td className="py-3.5 px-4 text-slate-700 font-medium">
                      {o.warehouse_name}
                    </td>
                    <td className="py-3.5 px-4 font-black text-slate-900">
                      ₹{o.total_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </td>
                    <td className="py-3.5 px-4">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold ${
                        o.status === 'CONFIRMED' || o.status === 'SYNCED'
                          ? 'bg-emerald-100 text-emerald-800'
                          : o.status === 'PENDING_APPROVAL'
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-red-100 text-red-800'
                      }`}>
                        {o.status}
                      </span>
                    </td>
                    <td className="py-3.5 px-4">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        o.tally_status === 'SYNCED'
                          ? 'bg-blue-100 text-blue-700'
                          : o.tally_status === 'FAILED'
                          ? 'bg-red-100 text-red-700'
                          : 'bg-slate-100 text-slate-600'
                      }`}>
                        {o.tally_status || 'NOT_ENQUEUED'}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-slate-500 font-mono text-[11px]">
                      {new Date(o.created_at).toLocaleString('en-IN', {
                        day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'
                      })}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        onClick={() => setSelectedOrder(o)}
                        className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 font-bold rounded-lg text-xs transition-colors inline-flex items-center space-x-1"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        <span>View</span>
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Order Details Drawer / Modal */}
      {selectedOrder && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-6 space-y-4">
            <div className="flex justify-between items-start border-b border-slate-100 pb-3">
              <div>
                <div className="flex items-center space-x-2">
                  <h2 className="text-lg font-black text-slate-900">{selectedOrder.order_number}</h2>
                  <span className="text-xs px-2 py-0.5 rounded bg-blue-100 text-blue-800 font-bold">
                    {selectedOrder.order_type}
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  Created by {selectedOrder.created_by_name || 'Counter Operator'}
                </p>
              </div>
              <button
                onClick={() => setSelectedOrder(null)}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Customer & Warehouse Meta */}
            <div className="grid grid-cols-2 gap-4 text-xs bg-slate-50 p-3.5 rounded-xl border border-slate-200">
              <div>
                <span className="text-slate-400 font-bold block uppercase text-[10px]">Customer</span>
                <span className="font-extrabold text-slate-900 text-sm">{selectedOrder.customer_name}</span>
              </div>
              <div>
                <span className="text-slate-400 font-bold block uppercase text-[10px]">Fulfillment Godown</span>
                <span className="font-extrabold text-slate-900 text-sm">{selectedOrder.warehouse_name}</span>
              </div>
            </div>

            {/* Line Items */}
            <div>
              <span className="text-xs font-bold text-slate-400 uppercase tracking-wider block mb-2">
                Order Items (Pack-Sized Units)
              </span>
              <div className="border border-slate-200 rounded-xl overflow-hidden divide-y divide-slate-100 text-xs">
                {selectedOrder.items.map(it => (
                  <div key={it.id} className="p-3 flex justify-between items-center bg-white">
                    <div>
                      <div className="font-bold text-slate-900">{it.product_name}</div>
                      <div className="text-[11px] text-slate-500 font-mono">
                        SKU: {it.product_sku} • {it.quantity} {it.pack_units} {it.cartons ? `(${it.cartons} Cartons)` : ''}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-black text-slate-900">₹{it.total_price.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</div>
                      <div className="text-[10px] text-slate-400">+₹{it.gst_amount.toLocaleString('en-IN')} GST</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Financial Breakdown */}
            <div className="bg-slate-50 rounded-xl p-4 text-xs space-y-1.5 border border-slate-200">
              <div className="flex justify-between text-slate-600">
                <span>Subtotal</span>
                <span>₹{selectedOrder.subtotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>GST (18% Intrastate CGST+SGST)</span>
                <span>₹{selectedOrder.gst_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-sm font-black text-slate-900 pt-2 border-t border-slate-200">
                <span>Grand Total</span>
                <span>₹{selectedOrder.total_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
            </div>

            {/* Captured Voice Transcript */}
            {selectedOrder.voice_transcript && (
              <div className="p-3 bg-blue-50/60 border border-blue-200 rounded-xl text-xs">
                <span className="font-bold text-blue-900 block mb-0.5 text-[10px] uppercase">Original Voice Transcript</span>
                <span className="text-blue-800 italic">"{selectedOrder.voice_transcript}"</span>
              </div>
            )}

            {cancelError && (
              <div className="p-2.5 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 font-bold">
                {cancelError}
              </div>
            )}

            <div className="flex justify-between items-center pt-2">
              {(selectedOrder.status === 'CONFIRMED' || selectedOrder.status === 'PENDING_APPROVAL') ? (
                <button
                  onClick={() => handleCancelOrder(selectedOrder.id)}
                  className="px-4 py-2 bg-red-50 hover:bg-red-100 text-red-700 border border-red-200 rounded-lg text-xs font-bold"
                >
                  Cancel Sales Order
                </button>
              ) : <div />}
              <button
                onClick={() => { setSelectedOrder(null); setCancelError(null); }}
                className="px-4 py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 rounded-lg text-xs font-bold"
              >
                Close Drawer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Full Audit Log Modal */}
      {showAuditModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-4 border-b border-slate-200 flex justify-between items-center bg-slate-50">
              <div className="flex items-center space-x-2">
                <History className="w-4 h-4 text-blue-600" />
                <span className="font-black text-slate-900 text-sm">Immutable Transaction Audit Trail</span>
              </div>
              <button
                onClick={() => setShowAuditModal(false)}
                className="p-1 text-slate-400 hover:text-slate-700"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4 overflow-y-auto divide-y divide-slate-100 text-xs">
              {auditLogs.map(log => (
                <div key={log.id} className="py-2.5 flex items-start justify-between gap-4">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 font-bold text-[10px]">{log.entity_type}</span>
                      <span className="font-extrabold text-slate-900">{log.action}</span>
                      <span className="text-slate-400">by {log.user_name}</span>
                    </div>
                    <p className="text-slate-600 mt-0.5">{log.details}</p>
                  </div>
                  <span className="text-[10px] font-mono text-slate-400 shrink-0">
                    {new Date(log.timestamp).toLocaleString('en-IN')}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Pilot Incident & Discrepancy Register */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center space-x-2">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              <span>Operational Incident &amp; Exception Reports</span>
            </h2>
            <p className="text-xs text-slate-500">
              Report SKU mismatches, godown count discrepancies, or Tally sync errors for audited owner/accountant resolution.
            </p>
          </div>
          <span className="text-xs font-bold px-2.5 py-1 rounded bg-slate-100 text-slate-700">
            {incidents.filter(i => i.status === 'OPEN' || i.status === 'INVESTIGATING').length} Open
          </span>
        </div>

        {incidentMsg && (
          <div className="text-xs px-3 py-2 rounded-lg bg-blue-50 border border-blue-200 text-blue-800 font-medium">
            {incidentMsg}
          </div>
        )}

        <form onSubmit={handleReportIncident} className="grid grid-cols-1 md:grid-cols-5 gap-2 text-xs">
          <select
            value={incidentCategory}
            onChange={(e) => setIncidentCategory(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-2 text-slate-900"
          >
            <option value="WRONG_SKU">Wrong SKU</option>
            <option value="STOCK_MISMATCH">Stock Mismatch</option>
            <option value="CREDIT_DISPUTE">Credit Dispute</option>
            <option value="TALLY_SYNC_ERROR">Tally Sync Error</option>
            <option value="OCR_ASR_ERROR">Voice/OCR Error</option>
            <option value="OTHER">Other</option>
          </select>
          <input
            type="number"
            placeholder="Order ID (opt)"
            value={incidentOrderId}
            onChange={(e) => setIncidentOrderId(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-2 text-slate-900"
          />
          <input
            type="text"
            placeholder="Short issue title"
            value={incidentTitle}
            onChange={(e) => setIncidentTitle(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-2 text-slate-900"
          />
          <input
            type="text"
            placeholder="Describe discrepancy..."
            value={incidentDesc}
            onChange={(e) => setIncidentDesc(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-2 text-slate-900"
          />
          <button
            type="submit"
            className="px-3 py-2 bg-slate-900 hover:bg-slate-800 text-white rounded-lg font-bold"
          >
            Report Incident
          </button>
        </form>

        {incidents.length > 0 && (
          <div className="divide-y divide-slate-100 border border-slate-100 rounded-lg overflow-hidden text-xs">
            {incidents.slice(0, 8).map(inc => (
              <div key={inc.id} className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 bg-white">
                <div>
                  <div className="font-bold text-slate-900">
                    #{inc.id} [{inc.category}] {inc.title}
                    {inc.order_id ? ` (Order #${inc.order_id})` : ''}
                  </div>
                  <div className="text-[11px] text-slate-500">{inc.description}</div>
                </div>
                <div className="flex items-center space-x-2">
                  <span className={`px-2 py-0.5 rounded font-bold text-[10px] ${
                    inc.status === 'RESOLVED' ? 'bg-emerald-100 text-emerald-800'
                    : inc.status === 'INVESTIGATING' ? 'bg-blue-100 text-blue-800'
                    : 'bg-amber-100 text-amber-800'
                  }`}>
                    {inc.status}
                  </span>
                  {(currentUser.role === 'owner' || currentUser.role === 'accountant') && inc.status !== 'RESOLVED' && (
                    <>
                      {inc.status === 'OPEN' && (
                        <button
                          type="button"
                          onClick={() => handleTransitionIncident(inc.id, 'INVESTIGATING')}
                          className="px-2 py-1 rounded bg-blue-50 text-blue-700 font-bold text-[11px]"
                        >
                          Investigate
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleTransitionIncident(inc.id, 'RESOLVED')}
                        className="px-2 py-1 rounded bg-emerald-50 text-emerald-700 font-bold text-[11px]"
                      >
                        Resolve
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
