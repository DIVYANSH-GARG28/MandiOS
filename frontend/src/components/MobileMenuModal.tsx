import React from 'react';
import {
  X, LayoutDashboard, Boxes, Users, ShieldCheck,
  RefreshCw, Settings, FileSpreadsheet, LogOut, ChevronRight
} from 'lucide-react';
import { User } from '../types';

interface MobileMenuModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectTab: (tab: string) => void;
  currentUser: User;
  pendingApprovalsCount: number;
  pendingTallyCount: number;
}

export const MobileMenuModal: React.FC<MobileMenuModalProps> = ({
  isOpen,
  onClose,
  onSelectTab,
  currentUser,
  pendingApprovalsCount,
  pendingTallyCount,
}) => {
  if (!isOpen) return null;

  const isOwner = currentUser.role === 'owner';
  const isAccountant = currentUser.role === 'accountant';

  const menuItems = [
    { id: 'inventory', label: 'Product Catalog & Inventory', sub: '100 SKUs & Balances', icon: Boxes },
    { id: 'customers', label: 'Customer Dealer Accounts', sub: '20 Dealers & Balances', icon: Users },
    ...(isOwner ? [{
      id: 'approvals',
      label: 'Owner Approvals',
      sub: 'Credit Limit Exception Requests',
      icon: ShieldCheck,
      badge: pendingApprovalsCount
    }] : []),
    ...(isOwner || isAccountant ? [{
      id: 'tally',
      label: 'Tally XML Sync',
      sub: 'Simulated Accounting Integration',
      icon: RefreshCw,
      badge: pendingTallyCount
    }] : []),
    ...(isOwner ? [{
      id: 'onboarding',
      label: 'CSV Data Setup & Import',
      sub: 'Download Templates & Upload Data',
      icon: FileSpreadsheet
    }] : []),
    { id: 'dashboard', label: 'Executive Dashboard', sub: 'Gross Revenue & Metrics', icon: LayoutDashboard },
    { id: 'settings', label: 'Settings & Diagnostics', sub: 'Godowns, PINs, Web Speech', icon: Settings },
  ];

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4">
      <div className="bg-white rounded-t-3xl sm:rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6 space-y-4 max-h-[85vh] overflow-y-auto animate-in slide-in-from-bottom duration-200">
        <div className="flex justify-between items-center border-b border-slate-100 pb-3">
          <div>
            <h2 className="text-base font-black text-slate-900">More Tools & Management</h2>
            <p className="text-xs text-slate-500">Logged in as {currentUser.full_name}</p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="space-y-2">
          {menuItems.map(item => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                onClick={() => {
                  onSelectTab(item.id);
                  onClose();
                }}
                className="w-full p-3.5 bg-slate-50 hover:bg-blue-50 border border-slate-200 hover:border-blue-200 rounded-xl text-left transition-all flex items-center justify-between group min-h-[56px]"
              >
                <div className="flex items-center space-x-3">
                  <div className="w-9 h-9 rounded-lg bg-white border border-slate-200 flex items-center justify-center text-slate-700 group-hover:text-blue-600 shrink-0">
                    <Icon className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="text-xs font-bold text-slate-900 group-hover:text-blue-700">{item.label}</div>
                    <div className="text-[11px] text-slate-400">{item.sub}</div>
                  </div>
                </div>
                <div className="flex items-center space-x-1.5">
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-black bg-red-500 text-white">
                      {item.badge}
                    </span>
                  )}
                  <ChevronRight className="w-4 h-4 text-slate-400 group-hover:translate-x-0.5 transition-transform" />
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
