import React, { useState, useEffect, useCallback } from 'react';
import {
  Search, SlidersHorizontal, ShoppingCart, ArrowRight, X
} from 'lucide-react';
import { InventoryItem, User, Warehouse } from '../types';
import { fetchInventory, adjustInventory } from '../services/api';

interface InventoryProps {
  currentUser: User;
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
  onStartOrderForProduct: (sku: string, brand: string, model: string) => void;
}

export const Inventory: React.FC<InventoryProps> = ({
  currentUser,
  warehouses,
  selectedWarehouse,
  onStartOrderForProduct,
}) => {
  const isOwner = currentUser.role === 'owner';
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [whFilter, setWhFilter] = useState<number | undefined>(selectedWarehouse?.id);
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [brandFilter, setBrandFilter] = useState<string>('ALL');

  const [adjustingItem, setAdjustingItem] = useState<InventoryItem | null>(null);
  const [onHandDelta, setOnHandDelta] = useState<number>(0);
  const [damagedDelta, setDamagedDelta] = useState<number>(0);
  const [blockedDelta, setBlockedDelta] = useState<number>(0);
  const [adjustSaving, setAdjustSaving] = useState<boolean>(false);
  const [adjustError, setAdjustError] = useState<string | null>(null);

  const brands = ['ALL', 'Philips', 'Havells', 'Syska', 'Crompton', 'Wipro', 'Orient', 'Polycab', 'Halonix'];

  const loadData = useCallback(() => {
    fetchInventory(whFilter, brandFilter === 'ALL' ? undefined : brandFilter)
      .then(data => {
        setItems(data);
        setLoadError(null);
        setLoading(false);
      })
      .catch(err => {
        setLoadError(err?.message || 'Failed to load inventory');
        setLoading(false);
      });
  }, [whFilter, brandFilter]);

  useEffect(() => {
    fetchInventory(whFilter, brandFilter === 'ALL' ? undefined : brandFilter)
      .then(data => {
        setItems(data);
        setLoadError(null);
        setLoading(false);
      })
      .catch(err => {
        setLoadError(err?.message || 'Failed to load inventory');
        setLoading(false);
      });
  }, [whFilter, brandFilter]);

  const handleSaveAdjustment = async () => {
    if (!adjustingItem) return;
    setAdjustSaving(true);
    setAdjustError(null);
    try {
      await adjustInventory(
        adjustingItem.product_id,
        adjustingItem.warehouse_id,
        onHandDelta,
        damagedDelta,
        blockedDelta
      );
      setAdjustingItem(null);
      setOnHandDelta(0);
      setDamagedDelta(0);
      setBlockedDelta(0);
      loadData();
    } catch (err: any) {
      setAdjustError(err?.message || 'Failed to adjust inventory');
    } finally {
      setAdjustSaving(false);
    }
  };

  const filteredItems = items.filter(it =>
    it.product_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
    it.product_sku.toLowerCase().includes(searchTerm.toLowerCase())
  );

  return (
    <div className="space-y-6 pb-16 sm:pb-0">
      {(loadError || adjustError) && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold flex items-center justify-between">
          <span>{loadError || adjustError}</span>
          <button type="button" onClick={loadData} className="underline ml-3">Retry</button>
        </div>
      )}
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-black text-slate-900">Wholesale Inventory Master</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-800">
              {filteredItems.length} Entries
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Real-time multi-godown inventory with strict wholesale formula: <strong>Available = On-Hand − Reserved − Damaged − Blocked</strong>
          </p>
        </div>

        {/* Godown Filter Tabs */}
        <div className="flex flex-wrap items-center gap-1 bg-slate-100 p-1 rounded-lg text-xs font-bold">
          <button
            onClick={() => setWhFilter(undefined)}
            className={`px-3 py-1.5 rounded-md transition-all ${
              !whFilter ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            All Godowns
          </button>
          {warehouses.map(w => (
            <button
              key={w.id}
              onClick={() => setWhFilter(w.id)}
              className={`px-3 py-1.5 rounded-md transition-all ${
                whFilter === w.id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {w.code}
            </button>
          ))}
        </div>
      </div>

      {/* Brand & Search Filters */}
      <div className="flex flex-col sm:flex-row items-center gap-3">
        <div className="relative flex-1 w-full">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search by SKU, wattage, or model (e.g. PHIL-18W, Panel, 36W Batten)..."
            className="w-full bg-white border border-slate-200 rounded-xl pl-10 pr-4 py-2.5 text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>

        <div className="flex items-center space-x-1 overflow-x-auto w-full sm:w-auto scrollbar-none">
          {brands.map(b => (
            <button
              key={b}
              onClick={() => setBrandFilter(b)}
              className={`px-3 py-2 rounded-lg text-xs font-semibold whitespace-nowrap transition-all ${
                brandFilter === b ? 'bg-blue-600 text-white' : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
            >
              {b}
            </button>
          ))}
        </div>
      </div>

      {/* Mobile Cards View */}
      <div className="space-y-3 md:hidden">
        {loading ? (
          <div className="p-8 text-center text-slate-400 text-xs bg-white rounded-2xl border border-slate-200">
            Loading catalog inventory...
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="p-8 text-center text-slate-400 text-xs bg-white rounded-2xl border border-slate-200">
            No products match current filters.
          </div>
        ) : (
          filteredItems.slice(0, 40).map(it => (
            <div key={it.id} className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-3">
              <div className="flex justify-between items-start gap-2">
                <div>
                  <h3 className="font-extrabold text-slate-900 text-sm leading-snug">{it.product_name}</h3>
                  <span className="text-[11px] font-mono font-semibold text-slate-400">{it.product_sku}</span>
                </div>
                <div className="text-right shrink-0">
                  <span className={`text-2xl font-black block ${
                    it.available_stock > 30 ? 'text-emerald-600' : it.available_stock > 0 ? 'text-amber-600' : 'text-red-600'
                  }`}>
                    {it.available_stock}
                  </span>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Available Pcs</span>
                </div>
              </div>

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

              <div className="pt-1 flex items-center justify-between text-xs gap-2">
                <span className="text-slate-400 text-[10px] truncate">{it.warehouse_name}</span>
                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => setAdjustingItem(it)}
                    className="px-2.5 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold rounded-lg text-xs"
                  >
                    Adjust
                  </button>
                  <button
                    onClick={() => onStartOrderForProduct(it.product_sku, '', it.product_name)}
                    className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 font-bold rounded-lg text-xs flex items-center space-x-1"
                  >
                    <ShoppingCart className="w-3.5 h-3.5" />
                    <span>Order Banao</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Desktop Inventory Table */}
      <div className="hidden md:block bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase font-bold text-[11px]">
              <tr>
                <th className="py-3.5 px-4">SKU Code</th>
                <th className="py-3.5 px-4">Product Details</th>
                <th className="py-3.5 px-4">Godown</th>
                <th className="py-3.5 px-4 text-center">On-Hand</th>
                <th className="py-3.5 px-4 text-center">Reserved</th>
                <th className="py-3.5 px-4 text-center">Damaged</th>
                <th className="py-3.5 px-4 text-center">Blocked</th>
                <th className="py-3.5 px-4 text-center bg-blue-50/60 text-blue-900">Available Stock</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-400">Loading catalog inventory...</td>
                </tr>
              ) : filteredItems.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-400">No products match current filters.</td>
                </tr>
              ) : (
                filteredItems.map(it => (
                  <tr key={it.id} className="hover:bg-slate-50/80 transition-colors">
                    <td className="py-3 px-4 font-mono font-bold text-slate-900">
                      {it.product_sku}
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-bold text-slate-900">{it.product_name}</div>
                    </td>
                    <td className="py-3 px-4 text-slate-600 font-medium">
                      {it.warehouse_name}
                    </td>
                    <td className="py-3 px-4 text-center font-semibold text-slate-700">
                      {it.on_hand}
                    </td>
                    <td className="py-3 px-4 text-center font-semibold text-amber-600">
                      {it.reserved}
                    </td>
                    <td className="py-3 px-4 text-center font-semibold text-red-500">
                      {it.damaged}
                    </td>
                    <td className="py-3 px-4 text-center font-semibold text-slate-400">
                      {it.blocked}
                    </td>
                    <td className="py-3 px-4 text-center bg-blue-50/40">
                      <span className={`inline-block font-black text-sm px-2.5 py-0.5 rounded-full ${
                        it.available_stock > 30
                          ? 'text-emerald-700 bg-emerald-100/80'
                          : it.available_stock > 0
                          ? 'text-amber-800 bg-amber-100/80'
                          : 'text-red-700 bg-red-100/80'
                      }`}>
                        {it.available_stock} pcs
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
                      {isOwner && (
                        <button
                          onClick={() => { setAdjustError(null); setAdjustingItem(it); }}
                          className="px-2.5 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold rounded-lg text-xs inline-flex items-center space-x-1"
                        >
                          <SlidersHorizontal className="w-3 h-3" />
                          <span>Adjust</span>
                        </button>
                      )}
                      <button
                        onClick={() => onStartOrderForProduct(it.product_sku, '', it.product_name)}
                        className="px-2.5 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 font-bold rounded-lg text-xs inline-flex items-center space-x-1"
                      >
                        <ShoppingCart className="w-3 h-3" />
                        <span>Order</span>
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Stock Adjustment Modal */}
      {adjustingItem && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6 space-y-4">
            <div className="flex justify-between items-start border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-black text-slate-900">Adjust Physical Stock</h2>
                <p className="text-xs text-slate-500 mt-0.5">{adjustingItem.product_sku} • {adjustingItem.warehouse_name}</p>
              </div>
              <button onClick={() => { setAdjustingItem(null); setAdjustError(null); }} className="p-1 text-slate-400 hover:text-slate-600">
                <X className="w-5 h-5" />
              </button>
            </div>
            {adjustError && (
              <div className="p-2.5 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 font-bold">
                {adjustError}
              </div>
            )}
            <div className="space-y-3 text-xs">
              <div>
                <label className="font-bold text-slate-700 block mb-1">On-Hand Delta (Current: {adjustingItem.on_hand})</label>
                <input
                  type="number"
                  value={onHandDelta}
                  onChange={(e) => setOnHandDelta(Number(e.target.value))}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Damaged Delta (Current: {adjustingItem.damaged})</label>
                <input
                  type="number"
                  value={damagedDelta}
                  onChange={(e) => setDamagedDelta(Number(e.target.value))}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 block mb-1">Blocked Delta (Current: {adjustingItem.blocked})</label>
                <input
                  type="number"
                  value={blockedDelta}
                  onChange={(e) => setBlockedDelta(Number(e.target.value))}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-xs"
                />
              </div>
            </div>
            <div className="flex justify-end space-x-2 pt-2">
              <button
                onClick={() => setAdjustingItem(null)}
                className="px-4 py-2 bg-slate-100 text-slate-700 rounded-lg text-xs font-bold"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveAdjustment}
                disabled={adjustSaving}
                className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-xs font-bold"
              >
                {adjustSaving ? 'Saving...' : 'Apply Adjustment'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
