import {
  LayoutDashboard, Mic, ShoppingCart, Boxes, Users,
  ShieldCheck, RefreshCw, Settings, LucideIcon
} from 'lucide-react';
import { User } from '../types';
import { Language, translations } from '../services/i18n';

export type ScreenId =
  | 'dashboard'
  | 'voice'
  | 'orders'
  | 'inventory'
  | 'customers'
  | 'approvals'
  | 'tally'
  | 'settings';

export interface NavItem {
  id: ScreenId;
  label: string;
  sub: string;
  icon: LucideIcon;
  highlight?: boolean;
  badge?: number;
}

export function getNavItems(
  currentUser: User,
  currentLang: Language,
  pendingApprovalsCount: number,
  pendingTallyCount: number
): NavItem[] {
  const t = translations[currentLang];
  const isOwner = currentUser.role === 'owner';
  const isAccountant = currentUser.role === 'accountant';

  return [
    { id: 'dashboard', label: 'Dashboard', sub: 'Live KPIs & Quick Actions', icon: LayoutDashboard },
    { id: 'voice', label: t.naya_order, sub: t.naya_order_sub, icon: Mic, highlight: true },
    { id: 'orders', label: t.mere_orders, sub: t.mere_orders_sub, icon: ShoppingCart },
    { id: 'inventory', label: 'Inventory', sub: t.stock_dekho_sub, icon: Boxes },
    { id: 'customers', label: 'Customers', sub: 'Verified Dealers & Credit Limits', icon: Users },
    ...(isOwner
      ? [{ id: 'approvals' as ScreenId, label: 'Approvals', sub: 'Credit Exception Requests', icon: ShieldCheck, badge: pendingApprovalsCount }]
      : []),
    ...(isOwner || isAccountant
      ? [{ id: 'tally' as ScreenId, label: 'Tally Sync', sub: 'Simulated XML Queue & Retries', icon: RefreshCw, badge: pendingTallyCount }]
      : []),
    { id: 'settings', label: 'Settings', sub: 'Godowns, PINs, CSV & Voice', icon: Settings },
  ];
}
