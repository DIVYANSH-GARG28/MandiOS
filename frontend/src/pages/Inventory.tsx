import React, { useState, useEffect } from 'react';
import {
  Boxes, Search, Building, RefreshCw, AlertTriangle,
  ArrowUpDown, SlidersHorizontal, CheckCircle2, Shield
} from 'lucide-react';
import { InventoryItem, Warehouse } from '../types';
import { fetchInventory, adjustInventory } from '../services/api';

interface InventoryProps {
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
}

export const Inventory: React.FC<InventoryProps> = ({ warehouses, selectedWarehouse }) => {
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [whFilter, setWhFilter] = useState<number | undefined>(selectedWarehouse?.id);
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [brandFilter, setBrandFilter] = useState<string>('ALL');

  const brands = ['ALL', 'Philips', 'Havells', 'Syska', 'Crompton', 'Wipro', 'Orient', 'Polycab', 'Halonix'];

  const loadData = () => {
    setLoading(true);
    fetchInventory(whFilter, brandFilter === 'ALL' ? undefined : brandFilter)
      .then(data => {
        setItems(data);
        setLoading(false);
      })
      .catch(err => {
        console.error(err);
        setLoading(false);
      });
  };

  useEffect(() => {
    loadData();
  }, [whFilter, brandFilter]);

  const filteredItems = items.filter(it =>
    it.product_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
    it.product_sku.toLowerCase().includes(searchTerm.toLowerCase())
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-black text-slate-900">Wholesale Inventory Master</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-800">
              100 Lighting SKUs
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Real-time multi-godown inventory with strict wholesale formula: <strong>Available = On-Hand − Reserved − Damaged − Blocked</strong>
          </p>
        </div>

        {/* Godown Filter Tabs */}
        <div className="flex items-center space-x-1 bg-slate-100 p-1 rounded-lg text-xs font-bold">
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

      {/* Inventory Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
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
                <th className="py-3.5 px-4 text-right">Last Sync</th>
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
                    <td className="py-3 px-4 text-right text-slate-400 font-mono text-[10px]">
                      {new Date(it.updated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
