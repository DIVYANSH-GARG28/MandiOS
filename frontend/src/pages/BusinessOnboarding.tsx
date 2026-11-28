import React, { useState, useEffect } from 'react';
import {
  FileSpreadsheet, Upload, Download, CheckCircle2, AlertTriangle,
  Building, RefreshCw, Trash2, ArrowRight, ShieldCheck, Sparkles
} from 'lucide-react';
import { fetchWarehouses } from '../services/api';

export const BusinessOnboarding: React.FC = () => {
  const [status, setStatus] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [uploadResult, setUploadResult] = useState<any>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);

  const checkStatus = () => {
    setLoading(true);
    fetch('/api/v1/onboarding/status')
      .then(r => r.json())
      .then(d => {
        setStatus(d);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  };

  useEffect(() => {
    checkStatus();
  }, []);

  const handleFileUpload = async (endpoint: string, file: File) => {
    setIsProcessing(true);
    setUploadError(null);
    setUploadResult(null);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(`/api/v1/onboarding/import/${endpoint}`, {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
        throw new Error(err.detail || 'Upload failed');
      }
      const data = await res.json();
      setUploadResult(data);
      setIsProcessing(false);
      checkStatus();
    } catch (err: any) {
      setUploadError(err.message || 'File import failed');
      setIsProcessing(false);
    }
  };

  const handleLoadSampleData = async () => {
    setIsProcessing(true);
    try {
      await fetch('/api/v1/onboarding/load-sample-catalog', { method: 'POST' });
      setIsProcessing(false);
      checkStatus();
      setUploadResult({
        entity: 'Sample Catalog',
        imported_count: 100,
        skipped_count: 0,
        total_rows: 100,
        errors: []
      });
    } catch (err: any) {
      setUploadError(err.message || 'Failed to load sample data');
      setIsProcessing(false);
    }
  };

  const handleResetToClean = async () => {
    if (!window.confirm('Kya aap sure hain? Yeh sabhi transactions, orders aur inventory ko saaf kar dega taaki aap apna real CSV data daal sakein.')) {
      return;
    }
    setIsProcessing(true);
    try {
      await fetch('/api/v1/onboarding/reset-to-empty', { method: 'POST' });
      setIsProcessing(false);
      checkStatus();
      setUploadResult(null);
    } catch (err: any) {
      setUploadError(err.message || 'Reset failed');
      setIsProcessing(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <span className="text-xs font-bold uppercase tracking-wider text-blue-600">Enterprise Onboarding</span>
            <span className="text-slate-300">•</span>
            <span className={`text-xs font-extrabold px-2 py-0.5 rounded-full ${
              status?.is_setup_complete ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
            }`}>
              {status?.is_setup_complete ? 'DATA CONFIGURED' : 'SETUP REQUIRED'}
            </span>
          </div>
          <h1 className="text-xl font-black text-slate-900 mt-1">Wholesale Data Setup & CSV Onboarding</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Import your genuine lighting SKUs, dealers, and godown stock using structured CSV templates.
          </p>
        </div>

        {/* Reset / Sample Data Actions */}
        <div className="flex items-center space-x-2">
          <button
            onClick={handleLoadSampleData}
            disabled={isProcessing}
            className="px-3.5 py-2 bg-blue-50 hover:bg-blue-100 text-blue-700 rounded-xl text-xs font-bold transition-all flex items-center space-x-1.5"
          >
            <Sparkles className="w-4 h-4 text-blue-600" />
            <span>Load Demo Data</span>
          </button>
          <button
            onClick={handleResetToClean}
            disabled={isProcessing}
            className="px-3 py-2 border border-red-200 hover:bg-red-50 text-red-600 rounded-xl text-xs font-bold transition-all flex items-center space-x-1"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>Reset Database</span>
          </button>
        </div>
      </div>

      {uploadResult && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-2xl text-xs space-y-1.5 text-emerald-900">
          <div className="flex items-center space-x-2 font-bold text-sm">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            <span>{uploadResult.entity} Import Processed!</span>
          </div>
          <div className="font-semibold">
            Imported: {uploadResult.imported_count} rows | Skipped / Existing: {uploadResult.skipped_count} rows | Total: {uploadResult.total_rows}
          </div>
          {uploadResult.errors.length > 0 && (
            <div className="mt-2 text-red-700 bg-white p-2 rounded-lg border border-red-200 font-mono text-[11px]">
              <span className="font-bold block">Validation Warnings:</span>
              {uploadResult.errors.map((e: string, i: number) => (
                <div key={i}>• {e}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {uploadError && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-2xl text-xs font-bold text-red-700 flex items-center space-x-2">
          <AlertTriangle className="w-4 h-4 text-red-500" />
          <span>{uploadError}</span>
        </div>
      )}

      {/* 3 CSV Upload Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {/* Step 1: Products CSV */}
        <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4 flex flex-col justify-between">
          <div className="space-y-2">
            <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center font-bold">
              1
            </div>
            <h3 className="text-base font-black text-slate-900">Product Master</h3>
            <p className="text-xs text-slate-500">
              Upload SKU, brand, wattage, color CCT, master carton pack size, and unit wholesale prices.
            </p>
          </div>

          <div className="space-y-2 pt-2 border-t border-slate-100">
            <a
              href="/api/v1/onboarding/templates/products.csv"
              download="products_template.csv"
              className="w-full py-2 bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-xl text-xs font-bold flex items-center justify-center space-x-1 transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download Template</span>
            </a>

            <label className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center justify-center space-x-1.5 cursor-pointer transition-colors shadow-sm">
              <Upload className="w-3.5 h-3.5" />
              <span>Upload Products CSV</span>
              <input
                type="file"
                accept=".csv"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleFileUpload('products', f);
                }}
              />
            </label>
          </div>
        </div>

        {/* Step 2: Customers CSV */}
        <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4 flex flex-col justify-between">
          <div className="space-y-2">
            <div className="w-10 h-10 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center font-bold">
              2
            </div>
            <h3 className="text-base font-black text-slate-900">Customer Dealers</h3>
            <p className="text-xs text-slate-500">
              Import registered electrical retail accounts, GSTIN, credit limits, and current balances.
            </p>
          </div>

          <div className="space-y-2 pt-2 border-t border-slate-100">
            <a
              href="/api/v1/onboarding/templates/customers.csv"
              download="customers_template.csv"
              className="w-full py-2 bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-xl text-xs font-bold flex items-center justify-center space-x-1 transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download Template</span>
            </a>

            <label className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center justify-center space-x-1.5 cursor-pointer transition-colors shadow-sm">
              <Upload className="w-3.5 h-3.5" />
              <span>Upload Customers CSV</span>
              <input
                type="file"
                accept=".csv"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleFileUpload('customers', f);
                }}
              />
            </label>
          </div>
        </div>

        {/* Step 3: Inventory Balances CSV */}
        <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4 flex flex-col justify-between">
          <div className="space-y-2">
            <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center font-bold">
              3
            </div>
            <h3 className="text-base font-black text-slate-900">Godown Inventory</h3>
            <p className="text-xs text-slate-500">
              Upload initial physical on-hand, damaged, and blocked quantities per godown code.
            </p>
          </div>

          <div className="space-y-2 pt-2 border-t border-slate-100">
            <a
              href="/api/v1/onboarding/templates/inventory.csv"
              download="inventory_template.csv"
              className="w-full py-2 bg-slate-50 hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-xl text-xs font-bold flex items-center justify-center space-x-1 transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download Template</span>
            </a>

            <label className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center justify-center space-x-1.5 cursor-pointer transition-colors shadow-sm">
              <Upload className="w-3.5 h-3.5" />
              <span>Upload Stock CSV</span>
              <input
                type="file"
                accept=".csv"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleFileUpload('inventory', f);
                }}
              />
            </label>
          </div>
        </div>
      </div>
    </div>
  );
};
