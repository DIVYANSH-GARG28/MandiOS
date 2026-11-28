import React, { useState, useEffect } from 'react';
import {
  Mic, Boxes, ShoppingCart, HelpCircle, Building2,
  ChevronRight, ArrowRight, ShieldCheck, Sparkles, Volume2
} from 'lucide-react';
import { User, Warehouse, Order } from '../types';
import { fetchOrders } from '../services/api';
import { Language, translations } from '../services/i18n';

interface OperatorHomeProps {
  currentUser: User;
  selectedWarehouse: Warehouse | null;
  onNavigateToVoice: () => void;
  onNavigateToStock: () => void;
  onNavigateToOrders: () => void;
  onOpenHelp: () => void;
  currentLang: Language;
  onLangChange: (lang: Language) => void;
}

export const OperatorHome: React.FC<OperatorHomeProps> = ({
  currentUser,
  selectedWarehouse,
  onNavigateToVoice,
  onNavigateToStock,
  onNavigateToOrders,
  onOpenHelp,
  currentLang,
  onLangChange,
}) => {
  const [recentOrders, setRecentOrders] = useState<Order[]>([]);
  const t = translations[currentLang];

  useEffect(() => {
    fetchOrders()
      .then(data => setRecentOrders(data.slice(0, 3)))
      .catch(() => {});
  }, []);

  return (
    <div className="space-y-6 max-w-xl mx-auto pb-16 sm:pb-0">
      {/* Top Welcome Card with Godown & Language Switcher */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs text-slate-400 font-bold uppercase tracking-wider">
              {currentUser.role === 'owner' ? 'Owner Portal' : 'Counter Operator Terminal'}
            </div>
            <h1 className="text-xl font-black text-slate-900 mt-0.5">
              Namaste, {currentUser.full_name.split(' ')[0]} ji! 👋
            </h1>
          </div>

          {/* Language Switcher */}
          <div className="flex items-center space-x-1 bg-slate-100 p-1 rounded-xl text-xs font-bold">
            <button
              onClick={() => onLangChange('hinglish')}
              className={`px-2.5 py-1 rounded-lg transition-all ${
                currentLang === 'hinglish' ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600'
              }`}
            >
              Hinglish
            </button>
            <button
              onClick={() => onLangChange('hindi')}
              className={`px-2.5 py-1 rounded-lg transition-all ${
                currentLang === 'hindi' ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600'
              }`}
            >
              हिंदी
            </button>
            <button
              onClick={() => onLangChange('english')}
              className={`px-2.5 py-1 rounded-lg transition-all ${
                currentLang === 'english' ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-600'
              }`}
            >
              EN
            </button>
          </div>
        </div>

        {/* Active Godown Pill & Help Button */}
        <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
          <div className="flex items-center space-x-2 text-slate-600">
            <Building2 className="w-4 h-4 text-blue-600 shrink-0" />
            <span className="font-semibold text-slate-700">
              Godown: <strong className="text-slate-900">{selectedWarehouse?.name || 'Bawana Godown'}</strong>
            </span>
          </div>
          <button
            onClick={onOpenHelp}
            className="flex items-center space-x-1 px-3 py-1.5 bg-blue-50 text-blue-700 rounded-lg font-bold hover:bg-blue-100 transition-colors"
          >
            <HelpCircle className="w-4 h-4" />
            <span>{t.help}</span>
          </button>
        </div>
      </div>

      {/* THE 3 PRIMARY ACTIONS (Minimum 48px Touch Targets) */}
      <div className="space-y-3.5">
        {/* Action 1: Naya Order (Big Blue Primary Action) */}
        <button
          onClick={onNavigateToVoice}
          className="w-full bg-blue-600 hover:bg-blue-700 active:scale-[0.98] text-white p-5 rounded-2xl shadow-lg shadow-blue-500/20 text-left transition-all flex items-center justify-between group min-h-[80px]"
        >
          <div className="flex items-center space-x-4">
            <div className="w-14 h-14 rounded-2xl bg-white/20 flex items-center justify-center shrink-0">
              <Mic className="w-7 h-7 text-white animate-pulse" />
            </div>
            <div>
              <div className="text-lg font-black tracking-tight">{t.naya_order}</div>
              <div className="text-xs text-blue-100 mt-0.5">{t.naya_order_sub}</div>
            </div>
          </div>
          <div className="w-9 h-9 rounded-full bg-white/10 flex items-center justify-center text-white group-hover:translate-x-1 transition-transform shrink-0">
            <ArrowRight className="w-5 h-5" />
          </div>
        </button>

        {/* Action 2: Stock Dekho */}
        <button
          onClick={onNavigateToStock}
          className="w-full bg-white hover:bg-slate-50 active:scale-[0.98] border-2 border-slate-200 hover:border-slate-300 text-slate-900 p-5 rounded-2xl shadow-sm text-left transition-all flex items-center justify-between group min-h-[76px]"
        >
          <div className="flex items-center space-x-4">
            <div className="w-12 h-12 rounded-xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600 shrink-0">
              <Boxes className="w-6 h-6" />
            </div>
            <div>
              <div className="text-base font-black text-slate-900">{t.stock_dekho}</div>
              <div className="text-xs text-slate-500 mt-0.5">{t.stock_dekho_sub}</div>
            </div>
          </div>
          <ChevronRight className="w-5 h-5 text-slate-400 group-hover:translate-x-1 transition-transform" />
        </button>

        {/* Action 3: Mere Orders */}
        <button
          onClick={onNavigateToOrders}
          className="w-full bg-white hover:bg-slate-50 active:scale-[0.98] border-2 border-slate-200 hover:border-slate-300 text-slate-900 p-5 rounded-2xl shadow-sm text-left transition-all flex items-center justify-between group min-h-[76px]"
        >
          <div className="flex items-center space-x-4">
            <div className="w-12 h-12 rounded-xl bg-emerald-50 border border-emerald-100 flex items-center justify-center text-emerald-600 shrink-0">
              <ShoppingCart className="w-6 h-6" />
            </div>
            <div>
              <div className="text-base font-black text-slate-900">{t.mere_orders}</div>
              <div className="text-xs text-slate-500 mt-0.5">{t.mere_orders_sub}</div>
            </div>
          </div>
          <ChevronRight className="w-5 h-5 text-slate-400 group-hover:translate-x-1 transition-transform" />
        </button>
      </div>

      {/* Operator Recent Quick Orders */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-slate-700 uppercase tracking-wider">
            {currentLang === 'hindi' ? 'हाल के ऑर्डर्स' : 'Aapke Haal Ke Orders'}
          </span>
          <button
            onClick={onNavigateToOrders}
            className="text-xs font-bold text-blue-600 hover:text-blue-700 flex items-center space-x-1"
          >
            <span>Sabhi Dekhein</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="divide-y divide-slate-100 text-xs">
          {recentOrders.length > 0 ? (
            recentOrders.map(o => (
              <div key={o.id} className="py-2.5 flex items-center justify-between">
                <div>
                  <span className="font-bold text-slate-900 font-mono">{o.order_number}</span>
                  <div className="text-slate-500 text-[11px]">{o.customer_name}</div>
                </div>
                <div className="text-right">
                  <span className="font-black text-slate-900">₹{o.total_amount.toLocaleString('en-IN')}</span>
                  <span className={`block text-[10px] font-bold ${
                    o.status === 'CONFIRMED' || o.status === 'SYNCED' ? 'text-emerald-600' : 'text-amber-600'
                  }`}>
                    {o.status}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <div className="py-3 text-center text-slate-400 text-xs">
              Koi purana order nahi hai. Pehla order banane ke liye upar Mic dabayein.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
