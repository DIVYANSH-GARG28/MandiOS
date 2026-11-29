import { Pagination } from '../components/Pagination';
import { usePagedCollection } from '../hooks/usePagedCollection';
import React, { useState, useCallback } from 'react';
import {
  RefreshCw, Code, Play,
  Copy, Check, FileCode, Server
} from 'lucide-react';
import {
  fetchTallyQueue,
  syncTallyEntry,
  fetchTallyReconciliation,
  reconcileUnknownTallyItem,
  retryDueTallyEntries,
  downloadTallyXml,
  fetchTallyXml,
  type TallyReconciliation,
} from '../services/api';

export const TallySync: React.FC = () => {
  const { items: queue, loading, error: queueError, pagination, reload: reloadQueue } = usePagedCollection(fetchTallyQueue);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [retrySummary, setRetrySummary] = useState<string | null>(null);
  const [selectedXml, setSelectedXml] = useState<string | null>(null);
  const [simulateFailure, setSimulateFailure] = useState<boolean>(false);
  const [syncingId, setSyncingId] = useState<number | null>(null);
  const [copied, setCopied] = useState<boolean>(false);
  const [reconciliation, setReconciliation] = useState<TallyReconciliation | null>(null);
  const loadReconciliation = useCallback(async (cursor: string | null, signal: AbortSignal) => {
    const result = await fetchTallyReconciliation(cursor, signal);
    if (!signal.aborted) setReconciliation(result.summary);
    return result;
  }, []);
  const { items: discrepancies, error: reconcileError, pagination: discrepancyPages, reload: reloadReconciliation } =
    usePagedCollection(loadReconciliation);
  const loadData = () => {
    reloadQueue();
    reloadReconciliation();
  };

  const handleSyncItem = async (queueId: number) => {
    setSyncingId(queueId);
    setSyncError(null);
    try {
      await syncTallyEntry(queueId, simulateFailure);
      setSyncingId(null);
      loadData();
    } catch (err: any) {
      setSyncError(err?.message || 'Tally sync failed');
      setSyncingId(null);
      loadData();
    }
  };

  const handleCopyXml = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const inspectXml = async (queueId: number) => {
    setSyncError(null);
    try {
      const response = await fetchTallyXml(queueId);
      setSelectedXml(await response.text());
    } catch (error) {
      setSyncError(error instanceof Error ? error.message : 'Failed to load Tally XML');
    }
  };

  const handleRetryDue = async () => {
    setSyncError(null);
    setRetrySummary(null);
    try {
      const res = await retryDueTallyEntries(20);
      setRetrySummary(`Due retry sweep (${res.mode}): processed ${res.processed}, synced ${res.synced}, failed ${res.failed}`);
      loadData();
    } catch (err: any) {
      setSyncError(err?.message || 'Retry sweep failed');
    }
  };

  return (
    <div className="space-y-6">
      {retrySummary && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-xs text-emerald-800 font-bold">
          {retrySummary}
        </div>
      )}
      {(syncError || queueError || reconcileError) && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold flex items-center justify-between">
          <span>{syncError || queueError || reconcileError}</span>
          <button type="button" onClick={() => { setSyncError(null); loadData(); }} className="underline ml-3">Retry</button>
        </div>
      )}
      {/* Simulation Banner */}
      <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-xs">
        <div className="flex items-center space-x-2 text-blue-900">
          <Server className="w-5 h-5 text-blue-600 shrink-0" />
          <div>
            <span className="font-extrabold uppercase">Tally Prime XML Integration (Simulated Broker)</span>
            <p className="text-blue-700 text-[11px] mt-0.5">
              Generates compliant Tally XML envelopes (Vouchers: Sales Order) with Party Ledger and Inventory entries.
            </p>
          </div>
        </div>

        {/* Simulate Failure Toggle + Retry Due */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleRetryDue}
            className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-bold shadow-xs"
          >
            Run Due Retries
          </button>
          <div className="flex items-center space-x-2 bg-white px-3 py-1.5 rounded-lg border border-blue-200">
            <span className="font-semibold text-slate-700">Simulate Network Error:</span>
            <button
              onClick={() => setSimulateFailure(!simulateFailure)}
              className={`w-9 h-5 rounded-full p-0.5 transition-colors ${
                simulateFailure ? 'bg-red-500' : 'bg-slate-300'
              }`}
            >
              <div className={`w-4 h-4 rounded-full bg-white transition-transform ${
                simulateFailure ? 'translate-x-4' : 'translate-x-0'
              }`} />
            </button>
          </div>
        </div>
      </div>

      {/* Reconciliation Stats Card */}
      {reconciliation && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm text-xs">
            <span className="text-slate-400 font-bold block uppercase text-[10px]">Total Queued</span>
            <span className="text-xl font-black text-slate-900 mt-1 block">{reconciliation.total_queued}</span>
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm text-xs">
            <span className="text-emerald-600 font-bold block uppercase text-[10px]">Synced Successfully</span>
            <span className="text-xl font-black text-emerald-700 mt-1 block">{reconciliation.synced}</span>
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm text-xs">
            <span className="text-red-500 font-bold block uppercase text-[10px]">Failed (Pending Retry)</span>
            <span className="text-xl font-black text-red-600 mt-1 block">{reconciliation.failed}</span>
          </div>
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm text-xs">
            <span className="text-blue-600 font-bold block uppercase text-[10px]">Sync Health</span>
            <span className="text-xl font-black text-blue-700 mt-1 block">{reconciliation.sync_health_percentage}%</span>
          </div>
          {(discrepancies.length > 0 || discrepancyPages.previous) && (
            <div className="col-span-2 sm:col-span-4 bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-900">
              <strong className="font-bold">Reconciliation Discrepancies </strong>
              {discrepancies.map((d, i) => (
                <span key={i} className="mr-3 font-mono text-[11px]">{d.order_number}: {d.issue}</span>
              ))}
              <Pagination label="Reconciliation pages" {...discrepancyPages} />
            </div>
          )}
        </div>
      )}

      {/* Queue Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-100 flex justify-between items-center">
          <h2 className="text-sm font-bold text-slate-900">Durable Tally Sync Queue</h2>
          <button
            onClick={loadData}
            className="p-1.5 text-slate-500 hover:text-slate-800 rounded-lg hover:bg-slate-50"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase font-bold text-[11px]">
              <tr>
                <th className="py-3 px-4">Queue ID</th>
                <th className="py-3 px-4">Order #</th>
                <th className="py-3 px-4">Customer</th>
                <th className="py-3 px-4">Attempts</th>
                <th className="py-3 px-4">Sync Status</th>
                <th className="py-3 px-4">Last Error</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-400">Loading queue...</td>
                </tr>
              ) : queue.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-400">Queue is empty.</td>
                </tr>
              ) : (
                queue.map(item => (
                  <tr key={item.id} className="hover:bg-slate-50/80">
                    <td className="py-3 px-4 font-mono font-bold text-slate-500">#{item.id}</td>
                    <td className="py-3 px-4 font-mono font-bold text-slate-900">{item.order_number}</td>
                    <td className="py-3 px-4 font-bold text-slate-800">{item.customer_name}</td>
                    <td className="py-3 px-4 text-slate-600 font-semibold">{item.attempts}</td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold ${
                        item.status === 'SYNCED'
                          ? 'bg-emerald-100 text-emerald-800'
                          : item.status === 'FAILED'
                          ? 'bg-red-100 text-red-800'
                          : 'bg-amber-100 text-amber-800'
                      }`}>
                        {item.status}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-red-600 font-mono text-[10px] max-w-xs truncate">
                      {item.last_error || '—'}
                    </td>
                    <td className="py-3 px-4 text-right space-x-2">
                      <button
                        onClick={() => inspectXml(item.id)}
                        className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded text-xs font-semibold inline-flex items-center space-x-1"
                      >
                        <Code className="w-3 h-3" />
                        <span>Inspect XML</span>
                      </button>

                      <button
                        onClick={() => downloadTallyXml(item.id, item.order_number)}
                        className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded text-xs font-semibold inline-flex items-center space-x-1"
                      >
                        <span>XML</span>
                      </button>

                      {item.status === 'UNKNOWN_NEEDS_RECONCILIATION' ? (
                        <button
                          onClick={async () => {
                            await reconcileUnknownTallyItem(item.id, 'MARK_SYNCED_IN_TALLY');
                            loadData();
                          }}
                          className="px-2.5 py-1 bg-amber-600 hover:bg-amber-700 text-white rounded text-xs font-bold inline-flex items-center space-x-1"
                        >
                          <span>Mark Reconciled</span>
                        </button>
                      ) : item.status !== 'SYNCED' && (
                        <button
                          onClick={() => handleSyncItem(item.id)}
                          disabled={syncingId === item.id}
                          className="px-3 py-1 bg-blue-600 hover:bg-blue-700 text-white rounded text-xs font-bold inline-flex items-center space-x-1"
                        >
                          {syncingId === item.id ? (
                            <RefreshCw className="w-3 h-3 animate-spin" />
                          ) : (
                            <Play className="w-3 h-3" />
                          )}
                          <span>Sync Now</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* XML Viewer Modal */}
      <Pagination label="Tally queue pages" {...pagination} />

      {selectedXml && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-3xl w-full max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-4 border-b border-slate-200 flex justify-between items-center bg-slate-50">
              <div className="flex items-center space-x-2">
                <FileCode className="w-4 h-4 text-blue-600" />
                <span className="font-black text-slate-900 text-sm">Generated Tally XML Envelope</span>
              </div>
              <div className="flex items-center space-x-2">
                <button
                  onClick={() => handleCopyXml(selectedXml)}
                  className="px-3 py-1.5 bg-white border border-slate-200 rounded-lg text-xs font-bold text-slate-700 hover:bg-slate-50 flex items-center space-x-1"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copied ? 'Copied!' : 'Copy XML'}</span>
                </button>
                <button
                  onClick={() => setSelectedXml(null)}
                  className="px-3 py-1.5 bg-slate-200 rounded-lg text-xs font-bold text-slate-700 hover:bg-slate-300"
                >
                  Close
                </button>
              </div>
            </div>
            <pre className="p-4 bg-slate-950 text-slate-100 font-mono text-xs overflow-auto flex-1 leading-relaxed">
              {selectedXml}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
};
