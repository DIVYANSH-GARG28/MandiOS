import React from 'react';
import {
  Mic, ShoppingCart, Boxes, Building2, UserCircle,
  LayoutDashboard, Menu, HelpCircle, LogOut, ShieldCheck
} from 'lucide-react';
import { User, Warehouse } from '../types';
import { Language } from '../services/i18n';
import { getNavItems, ScreenId } from '../config/navigation';

interface NavigationProps {
  currentTab: ScreenId;
  onTabChange: (tab: ScreenId | 'menu') => void;
  currentUser: User;
  onRequestRoleSwitch: () => void;
  onLogout: () => void;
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
  onRequestRoleSwitch,
  onLogout,
  warehouses,
  selectedWarehouse,
  onWarehouseChange,
  pendingApprovalsCount,
  pendingTallyCount,
  currentLang,
  onLangChange,
  onOpenHelp,
}) => {
  const desktopTabs = getNavItems(currentUser, currentLang, pendingApprovalsCount, pendingTallyCount);
  const activeNav = desktopTabs.find((t) => t.id === currentTab);

  const mobileBottomTabs: Array<{ id: ScreenId | 'menu'; label: string; icon: typeof Mic; highlight?: boolean; badge?: number }> = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'voice', label: 'Order', icon: Mic, highlight: true },
    { id: 'inventory', label: 'Stock', icon: Boxes },
    { id: 'orders', label: 'Orders', icon: ShoppingCart },
    { id: 'menu', label: 'More', icon: Menu, badge: pendingApprovalsCount + pendingTallyCount },
  ];

  return (
    <>
      {/* DESKTOP LEFT SIDEBAR (Jeevika-inspired crisp white SaaS shell) */}
      <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:fixed lg:inset-y-0 lg:left-0 bg-white border-r border-slate-200 z-40">
        {/* Brand Header */}
        <div
          className="h-16 px-5 flex items-center space-x-3 border-b border-slate-200 cursor-pointer shrink-0"
          onClick={() => onTabChange('dashboard')}
        >
          <div className="w-9 h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white font-bold shadow-md shadow-blue-600/20 shrink-0">
            <Mic className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center space-x-1.5">
              <span className="font-black text-lg text-slate-900 tracking-tight truncate">MandiFlow</span>
              <span className="text-[10px] font-black px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">OS</span>
            </div>
            <p className="text-[10px] text-slate-400 font-bold uppercase tracking-wider truncate">
              Wholesale Voice OS
            </p>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          <p className="px-3 pb-1 text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
            Workspace
          </p>
          {desktopTabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = currentTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTabChange(tab.id)}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-sm font-bold transition-all ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-sm shadow-blue-600/20'
                    : tab.highlight
                    ? 'bg-blue-50 text-blue-700 border border-blue-200/80 hover:bg-blue-100'
                    : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
                }`}
              >
                <span className="flex items-center space-x-2.5 min-w-0">
                  <Icon
                    className={`w-4 h-4 shrink-0 ${
                      isActive ? 'text-white' : tab.highlight ? 'text-blue-600' : 'text-slate-400'
                    }`}
                  />
                  <span className="truncate">{tab.label}</span>
                </span>
                {tab.badge !== undefined && tab.badge > 0 && (
                  <span
                    className={`ml-2 px-2 py-0.5 rounded-full text-[11px] font-extrabold ${
                      isActive ? 'bg-white text-blue-700' : 'bg-red-500 text-white'
                    }`}
                  >
                    {tab.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Sidebar Footer */}
        <div className="p-3 border-t border-slate-200 space-y-2 bg-slate-50/60">
          <button
            type="button"
            onClick={onOpenHelp}
            className="w-full flex items-center space-x-2 px-3 py-2 rounded-xl text-xs font-bold text-slate-700 bg-white border border-slate-200 hover:border-blue-300 hover:text-blue-700 transition-colors"
          >
            <HelpCircle className="w-4 h-4 text-blue-600 shrink-0" />
            <span>Operator Guide / Help</span>
          </button>
          <div className="px-3 py-1 flex items-center justify-between text-[11px] text-slate-500">
            <span className="flex items-center space-x-1 font-semibold">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>Light B2B SaaS</span>
            </span>
            <span className="font-mono text-[10px] text-slate-400">v1.0</span>
          </div>
        </div>
      </aside>

      {/* TOP UTILITY HEADER (All screens, offset on lg+ for sidebar) */}
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 shadow-sm lg:pl-64">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            {/* Mobile Logo / Desktop Active Page Title */}
            <div className="flex items-center space-x-2.5 min-w-0">
              <div
                className="lg:hidden flex items-center space-x-2 cursor-pointer min-w-0"
                onClick={() => onTabChange('dashboard')}
              >
                <div className="w-8 h-8 rounded-xl bg-blue-600 flex items-center justify-center text-white font-bold shadow-md shadow-blue-500/20 shrink-0">
                  <Mic className="w-4 h-4" />
                </div>
                <div className="flex items-center space-x-1 min-w-0">
                  <span className="font-black text-base text-slate-900 tracking-tight truncate">MandiFlow</span>
                  <span className="text-[10px] font-black px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">OS</span>
                </div>
              </div>

              <div className="hidden lg:flex items-center space-x-2 min-w-0">
                {activeNav && <activeNav.icon className="w-5 h-5 text-blue-600 shrink-0" />}
                <h1 className="text-base font-extrabold text-slate-900 tracking-tight truncate">
                  {activeNav?.label || 'Dashboard'}
                </h1>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-500">
                  Delhi NCR Wholesale
                </span>
              </div>
            </div>

            {/* Quick Godown, Language & User Role Controls */}
            <div className="flex items-center space-x-1.5 sm:space-x-3 shrink-0">
              <select
                aria-label="Language"
                className="bg-slate-100 font-bold text-slate-700 text-[11px] sm:text-xs px-2 py-1.5 rounded-lg border border-slate-200 focus:outline-none cursor-pointer"
                value={currentLang}
                onChange={(e) => onLangChange(e.target.value as Language)}
              >
                <option value="hinglish">Hinglish</option>
                <option value="hindi">हिंदी</option>
                <option value="english">English</option>
              </select>

              <div className="hidden sm:flex items-center space-x-1.5 bg-slate-100 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs">
                <Building2 className="w-3.5 h-3.5 text-slate-500" />
                <select
                  aria-label="Active Warehouse"
                  className="bg-transparent font-bold text-slate-800 border-none focus:outline-none cursor-pointer"
                  value={selectedWarehouse?.id || ''}
                  onChange={(e) => {
                    const wh = warehouses.find((w) => w.id === Number(e.target.value));
                    if (wh) onWarehouseChange(wh);
                  }}
                >
                  {warehouses.map((w) => (
                    <option key={w.id} value={w.id}>{w.code}</option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                onClick={onRequestRoleSwitch}
                className="flex items-center space-x-1 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-lg px-2 sm:px-2.5 py-1.5 text-[11px] sm:text-xs font-bold text-blue-900 transition-colors"
                title="Switch authenticated role"
              >
                <UserCircle className="w-3.5 h-3.5 text-blue-600 shrink-0" />
                <span>
                  {currentUser.full_name.split(' ')[0]}{' '}
                  <span className="hidden sm:inline">({currentUser.role.toUpperCase()})</span>
                </span>
              </button>

              <button
                type="button"
                onClick={onLogout}
                className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                title="Sign out"
                aria-label="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>

              <button
                type="button"
                onClick={onOpenHelp}
                className="lg:hidden p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg transition-colors"
                title="Help Walkthrough"
                aria-label="Help Walkthrough"
              >
                <HelpCircle className="w-5 h-5 text-blue-600" />
              </button>
            </div>
          </div>

          {/* Tablet (sm..lg) Horizontal Tabs */}
          <nav className="hidden sm:flex lg:hidden space-x-1 overflow-x-auto py-1.5 scrollbar-none border-t border-slate-100">
            {desktopTabs.map((tab) => {
              const Icon = tab.icon;
              const isActive = currentTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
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
                    <span
                      className={`ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-extrabold ${
                        isActive ? 'bg-white text-blue-700' : 'bg-red-500 text-white'
                      }`}
                    >
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* PERSISTENT MOBILE BOTTOM NAVIGATION */}
      <nav className="sm:hidden fixed bottom-0 left-0 right-0 z-50 bg-white border-t border-slate-200 shadow-lg flex justify-around items-center py-2 px-1">
        {mobileBottomTabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = currentTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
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
