import React, { useEffect, useState } from 'react';
import {
  TrendingUp, ShoppingBag, ShieldAlert, RefreshCw, AlertTriangle,
  ArrowRight, Mic, Boxes, ShoppingCart, HelpCircle
} from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { DashboardStats, PilotKpis, User, Warehouse } from '../types';
import { downloadPilotTelemetryExport, fetchDashboardStats, fetchPilotKpis } from '../services/api';
import { Language, translations } from '../services/i18n';

interface DashboardProps {
  currentUser: User;
  selectedWarehouse: Warehouse | null;
  currentLang: Language;
  onNavigateToVoice: () => void;
  onNavigateToApprovals: () => void;
  onNavigateToTally: () => void;
  onNavigateToInventory: () => void;
  onNavigateToOrders: () => void;
  onOpenHelp: () => void;
}

export const Dashboard: React.FC<DashboardProps> = ({
  currentUser,
  selectedWarehouse,
  currentLang,
  onNavigateToVoice,
  onNavigateToApprovals,
  onNavigateToTally,
  onNavigateToInventory,
  onNavigateToOrders,
  onOpenHelp,
}) => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [pilotKpis, setPilotKpis] = useState<PilotKpis | null>(null);
  const [includeDemoKpis, setIncludeDemoKpis] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const t = translations[currentLang];

  useEffect(() => {
    fetchDashboardStats()
      .then(data => {
        setStats(data);
        setLoadError(null);
        setLoading(false);
      })
      .catch(err => {
        setLoadError(err?.message || 'Failed to load dashboard telemetry');
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    fetchPilotKpis(includeDemoKpis)
      .then(data => setPilotKpis(data))
      .catch(() => {});
  }, [includeDemoKpis]);

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-blue-600"></div>
      </div>
    );
  }

  const chartData = stats?.warehouse_stats.map(w => ({
    name: w.code,
    availableUnits: w.total_available_units,
    orders: w.total_orders
  })) || [];

  return (
    <div className="space-y-6 pb-16 sm:pb-0">
      {loadError && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
          {loadError}
        </div>
      )}
      {/* Top Banner / Sleek Light SaaS Hero Callout */}
      <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-2.5 py-1 rounded-full bg-blue-50 border border-blue-200/80 text-blue-700 text-[11px] font-bold uppercase tracking-wider mb-2">
            <span>Namaste, {currentUser.full_name.split(' ')[0]} ji</span>
            <span>•</span>
            <span>{selectedWarehouse?.name || 'Bawana Industrial Godown'}</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight">MandiFlow OS Terminal</h1>
          <p className="text-slate-500 text-sm mt-1 max-w-xl">
            Voice-first wholesale execution with atomic stock reservation, credit limit controls, and simulated Tally Prime sync.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={onOpenHelp}
            className="flex items-center space-x-1.5 bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 px-4 py-3 rounded-xl font-bold text-xs transition-all min-h-[48px]"
          >
            <HelpCircle className="w-4 h-4 text-blue-600" />
            <span>{t.help}</span>
          </button>
          <button
            onClick={onNavigateToVoice}
            className="flex items-center space-x-2 bg-blue-600 hover:bg-blue-700 text-white px-5 py-3 rounded-xl font-bold transition-all shadow-sm shadow-blue-600/20 hover:-translate-y-0.5 active:scale-[0.98] min-h-[48px]"
          >
            <Mic className="w-5 h-5 text-white" />
            <span>{t.naya_order}</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Operator Quick Touch Actions */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
        <button
          onClick={onNavigateToVoice}
          className="bg-white hover:bg-blue-50/60 border border-slate-200 hover:border-blue-300 rounded-2xl p-4 text-left flex items-center justify-between transition-all duration-200 shadow-sm hover:-translate-y-0.5 hover:shadow-md min-h-[68px]"
        >
          <div className="flex items-center space-x-3">
            <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center shrink-0">
              <Mic className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-black text-slate-900">{t.naya_order}</div>
              <div className="text-xs text-slate-500">{t.naya_order_sub}</div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-blue-600 shrink-0" />
        </button>

        <button
          onClick={onNavigateToInventory}
          className="bg-white hover:bg-slate-50 border border-slate-200 hover:border-slate-300 rounded-xl p-4 text-left flex items-center justify-between transition-all shadow-sm min-h-[64px]"
        >
          <div className="flex items-center space-x-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
              <Boxes className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-black text-slate-900">{t.stock_dekho}</div>
              <div className="text-xs text-slate-500">{t.stock_dekho_sub}</div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
        </button>

        <button
          onClick={onNavigateToOrders}
          className="bg-white hover:bg-slate-50 border border-slate-200 hover:border-slate-300 rounded-xl p-4 text-left flex items-center justify-between transition-all shadow-sm min-h-[64px]"
        >
          <div className="flex items-center space-x-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
              <ShoppingCart className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-black text-slate-900">{t.mere_orders}</div>
              <div className="text-xs text-slate-500">{t.mere_orders_sub}</div>
            </div>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
        </button>
      </div>

      {/* KPI Cards Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Today's Orders */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Today's Orders</span>
            <div className="w-8 h-8 rounded-lg bg-blue-50 flex items-center justify-center text-blue-600">
              <ShoppingBag className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-black text-slate-900">{stats?.today_orders_count ?? 0}</span>
            <span className="text-xs text-slate-500 font-medium">Total: {stats?.total_orders_count ?? 0}</span>
          </div>
          <div className="mt-2 text-xs text-slate-500 flex items-center">
            <span className="text-emerald-600 font-bold mr-1">₹{(stats?.today_revenue ?? 0).toLocaleString('en-IN')}</span>
            <span>today revenue</span>
          </div>
        </div>

        {/* Gross Revenue */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Gross Revenue</span>
            <div className="w-8 h-8 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-600">
              <TrendingUp className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl font-black text-slate-900">₹{(stats?.total_revenue ?? 0).toLocaleString('en-IN')}</span>
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Across 3 active Delhi NCR warehouses
          </div>
        </div>

        {/* Pending Approvals */}
        <div
          onClick={onNavigateToApprovals}
          className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm hover:border-amber-300 transition-all cursor-pointer"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Credit Approvals</span>
            <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
              (stats?.pending_approvals_count ?? 0) > 0 ? 'bg-amber-100 text-amber-700' : 'bg-slate-50 text-slate-400'
            }`}>
              <ShieldAlert className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-black text-slate-900">{stats?.pending_approvals_count ?? 0}</span>
            {(stats?.pending_approvals_count ?? 0) > 0 && (
              <span className="text-xs font-bold text-amber-600 bg-amber-50 px-2 py-0.5 rounded">Action Required</span>
            )}
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Version-bound owner authorization
          </div>
        </div>

        {/* Tally Queue */}
        <div
          onClick={onNavigateToTally}
          className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm hover:border-blue-300 transition-all cursor-pointer"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Tally XML Sync</span>
            <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
              (stats?.pending_tally_count ?? 0) > 0 ? 'bg-blue-100 text-blue-700' : 'bg-emerald-50 text-emerald-600'
            }`}>
              <RefreshCw className={`w-4 h-4 ${(stats?.pending_tally_count ?? 0) > 0 ? 'animate-spin' : ''}`} />
            </div>
          </div>
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-2xl font-black text-slate-900">{stats?.pending_tally_count ?? 0}</span>
            <span className="text-xs text-slate-500 font-medium">Failed: {stats?.failed_tally_count ?? 0}</span>
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Durable broker queue simulation
          </div>
        </div>
      </div>

      {/* Main Grid: Warehouse Chart & Low Stock Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Warehouse Inventory Stock Chart */}
        <div className="lg:col-span-2 bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-base font-bold text-slate-900">Godown Stock & Orders Distribution</h2>
              <p className="text-xs text-slate-500">Available physical stock units vs sales order executions</p>
            </div>
            <span className="text-xs font-semibold px-2 py-1 bg-slate-100 rounded text-slate-600">
              Formula: On-Hand − Reserved − Damaged − Blocked
            </span>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 12, left: 6, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" />
                <XAxis dataKey="name" stroke="#64748B" fontSize={12} tickLine={false} />
                <YAxis width={54} stroke="#64748B" fontSize={12} tickLine={false} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E2E8F0', borderRadius: '8px', fontSize: '12px' }}
                />
                <Bar dataKey="availableUnits" name="Available Units" fill="#2563EB" radius={[4, 4, 0, 0]} />
                <Bar dataKey="orders" name="Orders Executed" fill="#93C5FD" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          {/* Godowns pill summary */}
          <div className="grid grid-cols-3 gap-3 mt-4 pt-4 border-t border-slate-100">
            {stats?.warehouse_stats.map(w => (
              <div key={w.id} className="text-center p-2 rounded-lg bg-slate-50">
                <span className="text-xs font-bold text-slate-700 block">{w.name}</span>
                <span className="text-sm font-extrabold text-blue-600">{w.total_available_units.toLocaleString('en-IN')} pcs</span>
              </div>
            ))}
          </div>
        </div>

        {/* Low Stock Alerts */}
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center space-x-2">
                <AlertTriangle className="w-5 h-5 text-amber-500" />
                <h2 className="text-base font-bold text-slate-900">Inventory Alerts</h2>
              </div>
              <span className="text-xs font-bold px-2 py-0.5 bg-amber-100 text-amber-700 rounded-full">
                {stats?.low_stock_count ?? 0} Reorder
              </span>
            </div>
            <p className="text-xs text-slate-500 mb-4">SKUs with available stock below configured reorder threshold</p>

            <div className="space-y-3">
              {stats?.low_stock_items && stats.low_stock_items.length > 0 ? (
                stats.low_stock_items.map((item, idx) => (
                  <div key={idx} className="p-3 bg-amber-50/50 border border-amber-200/60 rounded-lg text-xs">
                    <div className="font-bold text-slate-900 truncate">{item.product_name}</div>
                    <div className="flex justify-between items-center text-slate-500 mt-1">
                      <span>{item.warehouse}</span>
                      <span className="text-red-600 font-bold">{item.available} pcs (Min: {item.reorder_level})</span>
                    </div>
                  </div>
                ))
              ) : (
                <div className="p-4 text-center text-xs text-slate-400">All SKUs comfortably above reorder limit</div>
              )}
            </div>
          </div>

          <button
            onClick={onNavigateToInventory}
            className="w-full mt-4 py-2.5 text-xs font-bold text-blue-600 bg-blue-50 hover:bg-blue-100 rounded-lg transition-colors flex items-center justify-center space-x-1"
          >
            <span>View Full Product Catalog</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Pilot Operations Scorecard */}
      {pilotKpis && (
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-slate-900">Pilot Operations Scorecard</h2>
              <p className="text-xs text-slate-500">
                Measured strictly from persisted session telemetry • {pilotKpis.target_benchmark_label}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <label className="inline-flex items-center space-x-1.5 text-slate-600 font-semibold">
                <input
                  type="checkbox"
                  checked={includeDemoKpis}
                  onChange={(e) => setIncludeDemoKpis(e.target.checked)}
                />
                <span>Include Demo Sessions</span>
              </label>
              {(currentUser.role === 'owner' || currentUser.role === 'accountant') && (
                <button
                  onClick={() => downloadPilotTelemetryExport('csv', includeDemoKpis)}
                  className="px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold"
                >
                  Export Pilot CSV
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
              <div className="text-slate-500 font-bold">Routine Automation Rate</div>
              <div className="text-xl font-black text-slate-900 mt-0.5">
                {pilotKpis.eligible_denominator_zero ? '— (0 eligible)' : `${pilotKpis.routine_automation_rate_pct}%`}
              </div>
              <div className="text-[11px] text-slate-500">
                {pilotKpis.routine_automated_count}/{pilotKpis.routine_eligible_total} • Target: 70%
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
              <div className="text-slate-500 font-bold">Clarification Rate</div>
              <div className="text-xl font-black text-slate-900 mt-0.5">
                {pilotKpis.total_sessions === 0 ? '—' : `${pilotKpis.clarification_rate_pct}%`}
              </div>
              <div className="text-[11px] text-slate-500">
                {pilotKpis.clarification_sessions} of {pilotKpis.total_sessions} sessions
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
              <div className="text-slate-500 font-bold">Avg Processing</div>
              <div className="text-xl font-black text-slate-900 mt-0.5">
                {pilotKpis.avg_processing_ms !== null ? `${pilotKpis.avg_processing_ms} ms` : '—'}
              </div>
              <div className="text-[11px] text-slate-500">
                Exceptions: {pilotKpis.exception_rate_pct}%
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
              <div className="text-slate-500 font-bold">Live Tally Sync Rate</div>
              <div className="text-xl font-black text-slate-900 mt-0.5">
                {pilotKpis.live_tally_evaluated === 0 ? 'No live runs' : `${pilotKpis.live_tally_sync_rate_pct}%`}
              </div>
              <div className="text-[11px] text-slate-500">
                Simulated excluded: {pilotKpis.simulated_tally_count}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-100">
              <div className="text-slate-500 font-bold">Pilot Incidents</div>
              <div className="text-xl font-black text-slate-900 mt-0.5">
                {pilotKpis.open_incidents_count} Open
              </div>
              <div className="text-[11px] text-slate-500">
                {pilotKpis.resolved_incidents_count} Resolved
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Bottom Row: Recent Orders & Live Audit Logs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Recent Orders */}
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-bold text-slate-900">Recent Sales Orders</h2>
            <span className="text-xs text-slate-400">Database Live</span>
          </div>

          <div className="divide-y divide-slate-100">
            {stats?.recent_orders && stats.recent_orders.length > 0 ? (
              stats.recent_orders.map(o => (
                <div key={o.id} className="py-3 flex items-center justify-between">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="font-bold text-slate-900 text-sm">{o.order_number}</span>
                      <span className="text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-medium">
                        {o.warehouse_code}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">{o.customer_name} • {o.created_at}</p>
                  </div>
                  <div className="text-right">
                    <span className="font-extrabold text-sm text-slate-900 block">₹{o.total_amount.toLocaleString('en-IN')}</span>
                    <span className={`text-xs font-bold px-2 py-0.5 rounded-full inline-block ${
                      o.status === 'CONFIRMED' || o.status === 'SYNCED'
                        ? 'bg-emerald-100 text-emerald-700'
                        : o.status === 'PENDING_APPROVAL'
                        ? 'bg-amber-100 text-amber-700'
                        : 'bg-slate-100 text-slate-600'
                    }`}>
                      {o.status}
                    </span>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-400 py-4">No recent orders found.</p>
            )}
          </div>
        </div>

        {/* Live Audit Log */}
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-bold text-slate-900">Live Wholesale Audit Trail</h2>
            <span className="text-xs text-slate-400">Immutable Log</span>
          </div>

          <div className="space-y-3">
            {stats?.recent_audits && stats.recent_audits.length > 0 ? (
              stats.recent_audits.map(a => (
                <div key={a.id} className="flex items-start space-x-3 text-xs p-2 rounded-lg hover:bg-slate-50">
                  <div className="w-2 h-2 rounded-full bg-blue-500 mt-1.5 shrink-0" />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-800">{a.action}</span>
                      <span className="text-slate-400 font-mono text-[10px]">{a.timestamp}</span>
                    </div>
                    <p className="text-slate-500 text-[11px] truncate mt-0.5">{a.details}</p>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-400 py-4">No audit logs recorded yet.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
