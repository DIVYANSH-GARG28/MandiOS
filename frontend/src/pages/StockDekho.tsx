import React, { useState, useEffect } from 'react';
import {
  Boxes, Search, Mic, Building2, CheckCircle2,
  AlertTriangle, ArrowRight, RefreshCw, ShoppingCart
} from 'lucide-react';
import { InventoryItem, Warehouse } from '../types';
import { fetchInventory } from '../services/api';
import { Language, translations } from '../services/i18n';

interface StockDekhoProps {
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
  onStartOrderForProduct: (sku: string, brand: string, model: string) => void;
  currentLang: Language;
}

export const StockDekho: React.FC<StockDekhoProps> = ({
  warehouses,
  selectedWarehouse,
  onStartOrderForProduct,
  currentLang
}) => {
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [whId, setWhId] = useState<number | undefined>(selectedWarehouse?.id);
  const [searchTerm, setSearchTerm] = useState<string>('');
  const t = translations[currentLang];

  useEffect(() => {
    setLoading(true);
    fetchInventory(whId)
      .then(data => {
        setItems(data);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, [whId]);

  const filtered = items.filter(it =>
    it.product_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
    it.product_sku.toLowerCase().includes(searchTerm.toLowerCase())
  );

  return (
    <div className="space-y-5 max-w-xl mx-auto pb-16 sm:pb-0">
      {/* Header */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center space-x-2">
          <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center font-bold">
            <Boxes className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-black text-slate-900">{t.stock_dekho}</h1>
            <p className="text-xs text-slate-500">{t.stock_dekho_sub}</p>
          </div>
        </div>

        {/* Godown Selector Buttons */}
        <div className="grid grid-cols-3 gap-2 pt-1">
          {warehouses.map(w => (
            <button
              key={w.id}
              onClick={() => setWhId(w.id)}
              className={`py-2 px-2 rounded-xl text-xs font-bold transition-all border ${
                whId === w.id
                  ? 'bg-blue-600 text-white border-blue-600 shadow-sm'
                  : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
              }`}
            >
              {w.code}
            </button>
          ))}
        </div>
      </div>

      {/* Quick Search */}
      <div className="relative">
        <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3.5" />
        <input
          type="text"
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="Product search karein (e.g. Philips 18W, Batten, COB)..."
          className="w-full bg-white border border-slate-200 rounded-2xl pl-10 pr-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 shadow-sm"
        />
      </div>

      {/* Product Stock List */}
      <div className="space-y-3">
        {loading ? (
          <div className="p-8 text-center text-slate-400 text-xs bg-white rounded-2xl border border-slate-200">
            Stock check ho raha hai...
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-center text-slate-400 text-xs bg-white rounded-2xl border border-slate-200">
            Koi product nahi mila. Search badalkar dekhein.
          </div>
        ) : (
          filtered.slice(0, 20).map(it => {
            const isLow = it.available_stock < 30;

            return (
              <div
                key={it.id}
                className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-3"
              >
                <div className="flex justify-between items-start gap-2">
                  <div>
                    <h3 className="font-extrabold text-slate-900 text-sm leading-snug">{it.product_name}</h3>
                    <span className="text-[11px] font-mono font-semibold text-slate-400">{it.product_sku}</span>
                  </div>
                  {/* Huge Available Number */}
                  <div className="text-right shrink-0">
                    <span className={`text-2xl font-black block ${
                      it.available_stock > 30 ? 'text-emerald-600' : it.available_stock > 0 ? 'text-amber-600' : 'text-red-600'
                    }`}>
                      {it.available_stock}
                    </span>
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Available Pcs</span>
                  </div>
                </div>

                {/* Stock Breakdown Formula */}
                <div className="grid grid-cols-4 gap-1.5 bg-slate-50 p-2.5 rounded-xl text-center text-[11px] border border-slate-100">
                  <div>
                    <span className="text-slate-400 text-[9px] block uppercase font-bold">On-Hand</span>
                    <span className="font-bold text-slate-700">{it.on_hand}</span>
                  </div>
                  <div>
                    <span className="text-amber-500 text-[9px] block uppercase font-bold">Reserved</span>
                    <span className="font-bold text-amber-700">−{it.reserved}</span>
                  </div>
                  <div>
                    <span className="text-red-400 text-[9px] block uppercase font-bold">Damaged</span>
                    <span className="font-bold text-red-600">−{it.damaged}</span>
                  </div>
                  <div>
                    <span className="text-slate-400 text-[9px] block uppercase font-bold">Blocked</span>
                    <span className="font-bold text-slate-600">−{it.blocked}</span>
                  </div>
                </div>

                {/* Action button to create order directly for this product */}
                <div className="pt-1 flex items-center justify-between text-xs">
                  <span className="text-slate-400 text-[10px]">
                    Godown: <strong>{it.warehouse_name}</strong>
                  </span>
                  <button
                    onClick={() => onStartOrderForProduct(it.product_sku, '', it.product_name)}
                    className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 font-bold rounded-lg text-xs flex items-center space-x-1 transition-colors"
                  >
                    <ShoppingCart className="w-3.5 h-3.5" />
                    <span>Order Banao</span>
                    <ArrowRight className="w-3 h-3 ml-0.5" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
