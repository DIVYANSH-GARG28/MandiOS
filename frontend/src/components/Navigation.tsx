import React from 'react';
import {
  Mic, ShoppingCart, Boxes, Building2, UserCircle,
  LayoutDashboard, Menu, HelpCircle, LogOut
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

  const mobileBottomTabs: Array<{ id: ScreenId | 'menu'; label: string; icon: typeof Mic; highlight?: boolean; badge?: number }> = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'voice', label: 'Order', icon: Mic, highlight: true },
    { id: 'inventory', label: 'Stock', icon: Boxes },
    { id: 'orders', label: 'Orders', icon: ShoppingCart },
    { id: 'menu', label: 'More', icon: Menu, badge: pendingApprovalsCount + pendingTallyCount },
  ];

  return (
    <>
      {/* Top Header Bar */}
      <header className="sticky top-0 z-40 bg-white border-b border-slate-200 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            {/* Logo */}
            <div className="flex items-center space-x-2 cursor-pointer min-w-0 shrink" onClick={() => onTabChange('dashboard')}>
              <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white font-bold shadow-md shadow-blue-500/20 shrink-0">
                <Mic className="w-4 h-4 sm:w-5 sm:h-5" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center space-x-1">
                  <span className="font-black text-base sm:text-lg text-slate-900 tracking-tight truncate">MandiFlow</span>
                  <span className="hidden xs:inline sm:inline text-[10px] font-black px-1.5 py-0.2 rounded bg-blue-100 text-blue-700">OS</span>
                </div>
                <p className="text-[10px] text-slate-400 font-bold uppercase tracking-wider hidden sm:block">
                  Delhi NCR Wholesale Voice OS
                </p>
              </div>
            </div>

            {/* Quick Godown, Language & User Role Controls */}
            <div className="flex items-center space-x-1.5 sm:space-x-3 shrink-0">
              {/* Language Switcher Pill */}
              <select
                className="bg-slate-100 font-bold text-slate-700 text-[11px] sm:text-xs px-1.5 sm:px-2 py-1.5 rounded-lg border-none focus:outline-none cursor-pointer"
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

              {/* Authenticated User Badge & Switch Role */}
              <button
                onClick={onRequestRoleSwitch}
                className="flex items-center space-x-1 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-lg px-2 sm:px-2.5 py-1.5 text-[11px] sm:text-xs font-bold text-blue-900 transition-colors"
                title="Switch authenticated role"
              >
                <UserCircle className="w-3.5 h-3.5 text-blue-600 shrink-0" />
                <span>{currentUser.full_name.split(' ')[0]} <span className="hidden sm:inline">({currentUser.role.toUpperCase()})</span></span>
              </button>

              <button
                onClick={onLogout}
                className="p-1.5 text-slate-500 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors"
                title="Sign out"
                aria-label="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>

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
