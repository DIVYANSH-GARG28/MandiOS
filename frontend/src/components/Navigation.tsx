import React from 'react';
import {
  Mic, LayoutDashboard, ShoppingCart, Boxes, Users,
  ShieldCheck, RefreshCw, Settings, Building2, UserCircle,
  Home, FileSpreadsheet, Menu, HelpCircle
} from 'lucide-react';
import { User, Warehouse } from '../types';
import { Language, translations } from '../services/i18n';

interface NavigationProps {
  currentTab: string;
  onTabChange: (tab: string) => void;
  currentUser: User;
  onUserChange: (user: User) => void;
  allUsers: User[];
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
  onWarehouseChange: (wh: Warehouse) => void;
  pendingApprovalsCount: number;
  pendingTallyCount: number;
  currentLang: Language;
  onLangChange: (lang: Language) => void;
  onOpenHelp: () => void;
}

export const Navigation: React.FC<NavigationProps> = ({
  currentTab,
  onTabChange,
  currentUser,
  onUserChange,
  allUsers,
  warehouses,
  selectedWarehouse,
  onWarehouseChange,
  pendingApprovalsCount,
  pendingTallyCount,
  currentLang,
  onLangChange,
  onOpenHelp,
}) => {
  const t = translations[currentLang];

  // Role-based visibility
  const isOwner = currentUser.role === 'owner';
  const isAccountant = currentUser.role === 'accountant';

  const desktopTabs = [
    { id: 'home', label: 'Home', icon: Home },
    { id: 'voice', label: t.naya_order, icon: Mic, highlight: true },
    { id: 'stock', label: t.stock_dekho, icon: Boxes },
    { id: 'orders', label: t.mere_orders, icon: ShoppingCart },
    { id: 'inventory', label: 'Catalog', icon: Boxes },
    { id: 'customers', label: 'Customers', icon: Users },
    ...(isOwner ? [{ id: 'approvals', label: 'Approvals', icon: ShieldCheck, badge: pendingApprovalsCount }] : []),
    ...(isOwner || isAccountant ? [{ id: 'tally', label: 'Tally Sync', icon: RefreshCw, badge: pendingTallyCount }] : []),
    ...(isOwner ? [{ id: 'onboarding', label: 'CSV Setup', icon: FileSpreadsheet }] : []),
    { id: 'dashboard', label: 'Analytics', icon: LayoutDashboard },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

  const mobileBottomTabs = [
    { id: 'home', label: 'Home', icon: Home },
    { id: 'voice', label: 'Order', icon: Mic, highlight: true },
    { id: 'stock', label: 'Stock', icon: Boxes },
    { id: 'orders', label: 'Orders', icon: ShoppingCart },
    { id: 'menu', label: 'Menu', icon: Menu, badge: pendingApprovalsCount },
  ];

  return (
    <>
      {/* Top Header Bar */}
      <header className="sticky top-0 z-40 bg-white border-b border-slate-200 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            {/* Logo */}
            <div className="flex items-center space-x-2.5 cursor-pointer" onClick={() => onTabChange('home')}>
              <div className="w-9 h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white font-bold shadow-md shadow-blue-500/20">
                <Mic className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center space-x-1.5">
                  <span className="font-black text-lg text-slate-900 tracking-tight">MandiFlow</span>
                  <span className="text-[10px] font-black px-1.5 py-0.2 rounded bg-blue-100 text-blue-700">OS</span>
                </div>
                <p className="text-[10px] text-slate-400 font-bold uppercase tracking-wider hidden sm:block">
                  Delhi NCR Wholesale Voice OS
                </p>
              </div>
            </div>

            {/* Quick Godown, Language & User Role Controls */}
            <div className="flex items-center space-x-2 sm:space-x-3">
              {/* Language Switcher Pill */}
              <select
                className="bg-slate-100 font-bold text-slate-700 text-xs px-2 py-1.5 rounded-lg border-none focus:outline-none cursor-pointer"
                value={currentLang}
                onChange={(e) => onLangChange(e.target.value as Language)}
              >
                <option value="hinglish">Hinglish</option>
                <option value="hindi">हिंदी</option>
                <option value="english">English</option>
              </select>

              {/* Godown Selector */}
              <div className="hidden sm:flex items-center space-x-1.5 bg-slate-100 rounded-lg px-2.5 py-1.5 text-xs">
                <Building2 className="w-3.5 h-3.5 text-slate-500" />
                <select
                  className="bg-transparent font-bold text-slate-800 border-none focus:outline-none cursor-pointer"
                  value={selectedWarehouse?.id || ''}
                  onChange={(e) => {
                    const wh = warehouses.find(w => w.id === Number(e.target.value));
                    if (wh) onWarehouseChange(wh);
                  }}
                >
                  {warehouses.map(w => (
                    <option key={w.id} value={w.id}>{w.code}</option>
                  ))}
                </select>
              </div>

              {/* User Switcher */}
              <div className="flex items-center space-x-1.5 bg-blue-50 border border-blue-200 rounded-lg px-2.5 py-1.5 text-xs">
                <UserCircle className="w-3.5 h-3.5 text-blue-600" />
                <select
                  className="bg-transparent font-bold text-blue-900 border-none focus:outline-none cursor-pointer"
                  value={currentUser.id}
                  onChange={(e) => {
                    const u = allUsers.find(user => user.id === Number(e.target.value));
                    if (u) onUserChange(u);
                  }}
                >
                  {allUsers.map(u => (
                    <option key={u.id} value={u.id}>
                      {u.full_name.split(' ')[0]} ({u.role.toUpperCase()})
                    </option>
                  ))}
                </select>
              </div>

              {/* Help button */}
              <button
                onClick={onOpenHelp}
                className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg transition-colors"
                title="Help Walkthrough"
              >
                <HelpCircle className="w-5 h-5 text-blue-600" />
              </button>
            </div>
          </div>

          {/* Desktop Navigation Tabs (Hidden on small mobile screens to keep view uncluttered) */}
          <nav className="hidden sm:flex space-x-1 overflow-x-auto py-1 scrollbar-none border-t border-slate-100">
            {desktopTabs.map((tab) => {
              const Icon = tab.icon;
              const isActive = currentTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => onTabChange(tab.id)}
                  className={`flex items-center space-x-1.5 px-3 py-2 rounded-lg text-xs font-bold transition-all whitespace-nowrap min-h-[40px] ${
                    isActive
                      ? 'bg-blue-600 text-white shadow-sm'
                      : tab.highlight
                      ? 'text-blue-700 bg-blue-50 hover:bg-blue-100'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
                  }`}
                >
                  <Icon className={`w-3.5 h-3.5 ${isActive ? 'text-white' : tab.highlight ? 'text-blue-600' : 'text-slate-400'}`} />
                  <span>{tab.label}</span>
                  {tab.badge !== undefined && tab.badge > 0 && (
                    <span className={`ml-1 px-1.5 py-0.2 rounded-full text-[10px] font-extrabold ${
                      isActive ? 'bg-white text-blue-700' : 'bg-red-500 text-white'
                    }`}>
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* PERSISTENT MOBILE BOTTOM NAVIGATION (Strict requirement for mobile operators) */}
      <nav className="sm:hidden fixed bottom-0 left-0 right-0 z-50 bg-white border-t border-slate-200 shadow-lg flex justify-around items-center py-2 px-1">
        {mobileBottomTabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = currentTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => onTabChange(tab.id)}
              className={`flex flex-col items-center justify-center min-w-[56px] min-h-[48px] px-2 rounded-xl transition-all relative ${
                isActive ? 'text-blue-600 font-black' : 'text-slate-500 font-semibold hover:text-slate-900'
              }`}
            >
              <div className={`p-1.5 rounded-xl ${tab.highlight && !isActive ? 'bg-blue-50 text-blue-600' : isActive ? 'bg-blue-100/70 text-blue-700' : ''}`}>
                <Icon className="w-5 h-5" />
              </div>
              <span className="text-[10px] mt-0.5">{tab.label}</span>
              {tab.badge !== undefined && tab.badge > 0 && (
                <span className="absolute top-1 right-2 w-2 h-2 rounded-full bg-red-500" />
              )}
            </button>
          );
        })}
      </nav>
    </>
  );
};
