import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldAlert, CheckCircle2,
  AlertTriangle, KeyRound
} from 'lucide-react';
import { ApprovalRequest, User } from '../types';
import { fetchApprovals, actionApproval } from '../services/api';

interface ApprovalsProps {
  currentUser: User;
  onRefreshCount: () => void;
}

export const Approvals: React.FC<ApprovalsProps> = ({ currentUser, onRefreshCount }) => {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [ownerPin, setOwnerPin] = useState<string>('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const loadData = useCallback(() => {
    fetchApprovals()
      .then(data => {
        setApprovals(data);
        setLoading(false);
      })
      .catch(err => {
        setActionError(err?.message || 'Failed to load approval requests');
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    fetchApprovals()
      .then(data => {
        setApprovals(data);
        setLoading(false);
      })
      .catch(err => {
        setActionError(err?.message || 'Failed to load approval requests');
        setLoading(false);
      });
  }, []);

  const handleAction = async (approvalId: number, action: 'APPROVE' | 'REJECT') => {
    setActionError(null);
    setActionSuccess(null);

    if (!ownerPin) {
      setActionError('Please enter your Owner Authorization PIN.');
      return;
    }

    try {
      const res = await actionApproval(approvalId, action, ownerPin, `Reviewed by ${currentUser.full_name}`);
      setActionSuccess(`Request ${action === 'APPROVE' ? 'APPROVED' : 'REJECTED'} successfully! Order status: ${res.order_status}`);
      loadData();
      onRefreshCount();
    } catch (err: any) {
      setActionError(err.message || 'Action failed');
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <ShieldAlert className="w-5 h-5 text-amber-500" />
            <h1 className="text-xl font-black text-slate-900">Owner Credit Exception Approvals</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-amber-100 text-amber-800">
              {approvals.filter(a => a.status === 'PENDING').length} Pending
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Authorizes credit limit breaches with version-bound security lock and authenticated Owner PIN.
          </p>
        </div>

        {/* Owner PIN Input widget */}
        <div className="flex items-center space-x-2 bg-slate-50 border border-slate-200 rounded-xl p-2 text-xs">
          <KeyRound className="w-4 h-4 text-slate-400" />
          <span className="font-semibold text-slate-600">Owner PIN:</span>
          <input
            type="password"
            value={ownerPin}
            onChange={(e) => setOwnerPin(e.target.value)}
            className="w-24 bg-white border border-slate-200 rounded px-2 py-1 font-mono font-bold text-center text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
            placeholder="Enter PIN"
          />
        </div>
      </div>

      {actionSuccess && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-xl text-xs font-bold flex items-center space-x-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {actionError && (
        <div className="p-3 bg-red-50 border border-red-200 text-red-800 rounded-xl text-xs font-bold flex items-center space-x-2">
          <AlertTriangle className="w-4 h-4 text-red-600" />
          <span>{actionError}</span>
        </div>
      )}

      {/* Approvals List */}
      <div className="space-y-4">
        {loading ? (
          <div className="text-center py-12 text-slate-400 text-xs">Loading approval requests...</div>
        ) : approvals.length === 0 ? (
          <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-slate-400 text-xs">
            No credit exception requests currently waiting for approval.
          </div>
        ) : (
          approvals.map(req => {
            const isPending = req.status === 'PENDING';

            return (
              <div
                key={req.id}
                className={`bg-white rounded-xl border p-5 shadow-sm space-y-4 transition-all ${
                  isPending ? 'border-amber-300 ring-1 ring-amber-200/50' : 'border-slate-200 opacity-80'
                }`}
              >
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="font-bold text-slate-900 text-sm">{req.order_number}</span>
                      <span className="text-xs text-slate-400">•</span>
                      <span className="font-extrabold text-blue-700 text-sm">{req.customer_name}</span>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Requested by {req.requested_by_name || 'Counter Operator'} on {new Date(req.created_at).toLocaleString('en-IN')}
                    </p>
                  </div>
                  <div className="flex items-center space-x-2">
                    <span className="text-[10px] font-mono text-slate-400">Ver: #{req.order_version}</span>
                    <span className={`text-xs font-extrabold px-3 py-1 rounded-full ${
                      req.status === 'APPROVED'
                        ? 'bg-emerald-100 text-emerald-800'
                        : req.status === 'REJECTED'
                        ? 'bg-red-100 text-red-800'
                        : 'bg-amber-100 text-amber-800 animate-pulse'
                    }`}>
                      {req.status}
                    </span>
                  </div>
                </div>

                {/* Financial Breach Details Grid */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50 p-3.5 rounded-xl text-xs border border-slate-200">
                  <div>
                    <span className="text-slate-400 font-bold block uppercase text-[10px]">Order Value</span>
                    <span className="font-black text-slate-900 text-sm">₹{req.order_amount.toLocaleString('en-IN')}</span>
                  </div>
                  <div>
                    <span className="text-slate-400 font-bold block uppercase text-[10px]">Current Outstanding</span>
                    <span className="font-bold text-slate-700 text-sm">₹{req.current_outstanding.toLocaleString('en-IN')}</span>
                  </div>
                  <div>
                    <span className="text-slate-400 font-bold block uppercase text-[10px]">Credit Limit</span>
                    <span className="font-bold text-slate-700 text-sm">₹{req.credit_limit.toLocaleString('en-IN')}</span>
                  </div>
                  <div>
                    <span className="text-red-500 font-bold block uppercase text-[10px]">Breach Amount</span>
                    <span className="font-black text-red-600 text-sm">₹{req.breach_amount.toLocaleString('en-IN')}</span>
                  </div>
                </div>

                {/* Reason */}
                <div className="text-xs text-slate-700 bg-amber-50/60 border border-amber-200/80 p-3 rounded-lg">
                  <span className="font-bold text-amber-900 mr-1">System Rationale:</span>
                  <span>{req.reason}</span>
                </div>

                {/* Owner Action Buttons (for PENDING requests) */}
                {isPending && (
                  <div className="flex items-center justify-end space-x-3 pt-2">
                    <button
                      onClick={() => handleAction(req.id, 'REJECT')}
                      className="px-4 py-2 border border-red-300 text-red-700 hover:bg-red-50 font-bold text-xs rounded-xl transition-all"
                    >
                      Reject Order
                    </button>
                    <button
                      onClick={() => handleAction(req.id, 'APPROVE')}
                      className="px-5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs rounded-xl transition-all shadow-sm flex items-center space-x-1"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>Approve with PIN</span>
                    </button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
