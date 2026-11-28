import React, { useState, useEffect } from 'react';
import {
  Building2, Users, KeyRound, Mic, Volume2,
  Server, CheckCircle2, AlertTriangle, Upload, Download,
  Trash2, Sparkles, Lock
} from 'lucide-react';
import { Warehouse, User } from '../types';
import { speechManager } from '../services/speech';
import { loginUser, verifySession } from '../services/api';

interface SettingsProps {
  warehouses: Warehouse[];
  users: User[];
  currentUser: User;
  onUserChange: (user: User, token?: string) => void;
  sessionToken: string | null;
  onSessionExpired: () => void;
}

export const Settings: React.FC<SettingsProps> = ({
  warehouses,
  users,
  currentUser,
  onUserChange,
  sessionToken,
  onSessionExpired,
}) => {
  const [testSpeechStatus, setTestSpeechStatus] = useState<string | null>(null);
  const [pinInputs, setPinInputs] = useState<Record<string, string>>({});
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);

  // CSV Onboarding state (integrated here instead of a separate duplicate screen)
  const [onboardingStatus, setOnboardingStatus] = useState<any>(null);
  const [uploadResult, setUploadResult] = useState<any>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);

  const speechSupported = speechManager.checkSupport();

  const loadOnboardingStatus = () => {
    fetch('/api/v1/onboarding/status')
      .then(r => r.json())
      .then(d => setOnboardingStatus(d))
      .catch(() => {});
  };

  useEffect(() => {
    loadOnboardingStatus();
  }, []);

  const handleTestTTS = () => {
    setTestSpeechStatus('Speaking...');
    speechManager.speak('Namaste! MandiFlow OS voice system bilkul taiyar hai.', () => {
      setTestSpeechStatus('TTS Test Complete');
      setTimeout(() => setTestSpeechStatus(null), 3000);
    });
  };

  const handlePinLogin = async (u: User) => {
    setAuthError(null);
    setAuthMessage(null);
    const pin = pinInputs[u.username] || '';
    if (!pin) {
      setAuthError(`Enter PIN for ${u.username} (Demo PIN: ${u.role === 'owner' ? '9999' : u.role === 'accountant' ? '5678' : '1234'})`);
      return;
    }
    try {
      const res = await loginUser(u.username, pin);
      onUserChange(res.user as User, res.token);
      setAuthMessage(`Authenticated as ${res.user.full_name} (${res.user.role.toUpperCase()})`);
    } catch (err: any) {
      setAuthError(err.message || 'Authentication failed');
    }
  };

  const handleVerifySession = async () => {
    setAuthError(null);
    setAuthMessage(null);
    if (!sessionToken) {
      setAuthError('No active signed session token. Authenticate with PIN below.');
      return;
    }
    try {
      const res = await verifySession(sessionToken);
      setAuthMessage(`Session valid for ${res.user.full_name} (expires ${new Date(res.exp * 1000).toLocaleTimeString()})`);
    } catch (err: any) {
      setAuthError(err.message || 'Session expired');
      onSessionExpired();
    }
  };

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
      loadOnboardingStatus();
    } catch (err: any) {
      setUploadError(err.message || 'File import failed');
    } finally {
      setIsProcessing(false);
    }
  };

  const handleLoadSampleData = async () => {
    setIsProcessing(true);
    setUploadError(null);
    try {
      await fetch('/api/v1/onboarding/load-sample-catalog', { method: 'POST' });
      loadOnboardingStatus();
      setUploadResult({
        entity: 'Sample Catalog',
        imported_count: 100,
        skipped_count: 0,
        total_rows: 100,
        errors: []
      });
    } catch (err: any) {
      setUploadError(err.message || 'Failed to load sample data');
    } finally {
      setIsProcessing(false);
    }
  };

  const handleResetToClean = async () => {
    if (!window.confirm('Kya aap sure hain? Yeh sabhi transactions, orders aur inventory ko saaf kar dega.')) {
      return;
    }
    setIsProcessing(true);
    setUploadError(null);
    try {
      await fetch('/api/v1/onboarding/reset-to-empty', { method: 'POST' });
      loadOnboardingStatus();
      setUploadResult(null);
    } catch (err: any) {
      setUploadError(err.message || 'Reset failed');
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="space-y-6 pb-16 sm:pb-0">
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <h1 className="text-xl font-black text-slate-900">System Configuration & Master Settings</h1>
        <p className="text-xs text-slate-500 mt-1">
          Multi-godown operations, authenticated role-based profiles, voice engine diagnostics, and CSV data onboarding
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Godowns & Fulfillment Centers */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex items-center space-x-2 border-b border-slate-100 pb-3">
            <Building2 className="w-5 h-5 text-blue-600" />
            <h2 className="text-sm font-bold text-slate-900">Active Warehouses (Godowns)</h2>
          </div>

          <div className="space-y-3">
            {warehouses.map(w => (
              <div key={w.id} className="p-3 bg-slate-50 border border-slate-200 rounded-xl text-xs space-y-1">
                <div className="flex justify-between items-center">
                  <span className="font-extrabold text-slate-900 text-sm">{w.name}</span>
                  <span className="text-[10px] font-mono font-bold bg-blue-100 text-blue-800 px-2 py-0.5 rounded">
                    CODE: {w.code}
                  </span>
                </div>
                <p className="text-slate-600">{w.address}</p>
                <div className="flex justify-between text-slate-400 text-[11px] pt-1">
                  <span>Manager: {w.contact_person || 'N/A'}</span>
                  <span>{w.contact_phone}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Demo User Roles & PIN Authentication */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center space-x-2">
              <Users className="w-5 h-5 text-blue-600" />
              <h2 className="text-sm font-bold text-slate-900">Role Authentication & Session</h2>
            </div>
            <button
              onClick={handleVerifySession}
              className="text-[11px] font-bold px-2.5 py-1 bg-slate-100 hover:bg-slate-200 rounded-lg text-slate-700 flex items-center space-x-1"
            >
              <Lock className="w-3 h-3" />
              <span>Verify Session</span>
            </button>
          </div>

          {authMessage && (
            <div className="p-2.5 bg-emerald-50 border border-emerald-200 rounded-lg text-xs text-emerald-800 font-bold">
              {authMessage}
            </div>
          )}
          {authError && (
            <div className="p-2.5 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 font-bold">
              {authError}
            </div>
          )}

          <div className="space-y-3">
            {users.map(u => {
              const isCurrent = u.id === currentUser.id;
              const pinDisplay = u.role === 'owner' ? '9999' : (u.role === 'accountant' ? '5678' : '1234');

              return (
                <div
                  key={u.id}
                  className={`p-3 rounded-xl border text-xs flex flex-col sm:flex-row justify-between sm:items-center gap-2 transition-all ${
                    isCurrent ? 'bg-blue-50 border-blue-300 ring-1 ring-blue-300' : 'bg-slate-50 border-slate-200'
                  }`}
                >
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="font-extrabold text-slate-900">{u.full_name}</span>
                      <span className={`text-[10px] font-bold px-1.5 py-0.2 rounded uppercase ${
                        u.role === 'owner' ? 'bg-amber-100 text-amber-800' :
                        u.role === 'accountant' ? 'bg-purple-100 text-purple-800' : 'bg-slate-200 text-slate-700'
                      }`}>
                        {u.role}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500 font-mono mt-0.5">
                      Username: {u.username} • Demo PIN: <strong className="text-slate-900">{pinDisplay}</strong>
                    </div>
                  </div>

                  <div className="flex items-center space-x-1.5">
                    <input
                      type="password"
                      value={pinInputs[u.username] || ''}
                      onChange={(e) => setPinInputs(prev => ({ ...prev, [u.username]: e.target.value }))}
                      placeholder="PIN"
                      className="w-16 bg-white border border-slate-200 rounded-lg px-2 py-1.5 font-mono text-xs text-center"
                    />
                    <button
                      onClick={() => handlePinLogin(u)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center space-x-1 ${
                        isCurrent
                          ? 'bg-blue-600 text-white'
                          : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-100'
                      }`}
                    >
                      <KeyRound className="w-3 h-3" />
                      <span>{isCurrent ? 'Re-Auth' : 'Login'}</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Voice Engine Diagnostics */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex items-center space-x-2 border-b border-slate-100 pb-3">
            <Mic className="w-5 h-5 text-blue-600" />
            <h2 className="text-sm font-bold text-slate-900">Voice Interface Diagnostics</h2>
          </div>

          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Web Speech API Support:</span>
              {speechSupported ? (
                <span className="font-bold text-emerald-600 flex items-center">
                  <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                  Browser Supported
                </span>
              ) : (
                <span className="font-bold text-amber-600 flex items-center">
                  <AlertTriangle className="w-3.5 h-3.5 mr-1" />
                  Unsupported (Typing Fallback Active)
                </span>
              )}
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Language Recognition:</span>
              <span className="font-mono font-bold text-slate-900">hi-IN (Hindi) / en-IN (Indian English)</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Acoustic / Accent Normalizer:</span>
              <span className="font-bold text-blue-600">RapidFuzz + Delhi NCR / Western UP / Haryanvi</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-600">Indian Numbering Interpreter:</span>
              <span className="font-bold text-slate-800">pachaas (50), dedh sau (150), dhai sau (250)</span>
            </div>

            <div className="pt-2">
              <button
                onClick={handleTestTTS}
                className="w-full py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold rounded-lg transition-colors flex items-center justify-center space-x-2 text-xs"
              >
                <Volume2 className="w-4 h-4 text-blue-600" />
                <span>Test Hindi Text-to-Speech (TTS) Output</span>
              </button>
              {testSpeechStatus && (
                <p className="text-[11px] text-center text-blue-600 font-semibold mt-1.5">{testSpeechStatus}</p>
              )}
            </div>
          </div>
        </div>

        {/* Wholesale Architecture & ERP */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex items-center space-x-2 border-b border-slate-100 pb-3">
            <Server className="w-5 h-5 text-blue-600" />
            <h2 className="text-sm font-bold text-slate-900">Architecture & ERP Connectivity</h2>
          </div>

          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Theme Specification:</span>
              <span className="font-bold text-slate-900">Pure White B2B SaaS (#FFFFFF / #F8FAFC / #2563EB)</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Stock Formula:</span>
              <span className="font-mono font-bold text-blue-700">On-Hand − Reserved − Damaged − Blocked</span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Concurrency Control:</span>
              <span className="font-bold text-emerald-600">Optimistic Version-Bound Locking</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-600">Tally Integration:</span>
              <span className="font-bold text-slate-900">XML Broker Queue (Simulated Port 9000)</span>
            </div>
          </div>
        </div>
      </div>

      {/* CSV Setup & Catalog Onboarding (Consolidated into Settings) */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 border-b border-slate-100 pb-3">
          <div>
            <div className="flex items-center space-x-2">
              <h2 className="text-sm font-bold text-slate-900">Wholesale Data Setup & CSV Onboarding</h2>
              {onboardingStatus && (
                <span className={`text-[10px] font-extrabold px-2 py-0.5 rounded-full ${
                  onboardingStatus.is_setup_complete ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                }`}>
                  {onboardingStatus.products_count} SKUs • {onboardingStatus.customers_count} Customers
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Download CSV templates or import products, dealers, and godown stock balances.
            </p>
          </div>
          <div className="flex items-center space-x-2">
            <button
              onClick={handleLoadSampleData}
              disabled={isProcessing}
              className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 rounded-lg text-xs font-bold flex items-center space-x-1"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Load Demo Data</span>
            </button>
            <button
              onClick={handleResetToClean}
              disabled={isProcessing}
              className="px-3 py-1.5 border border-red-200 hover:bg-red-50 text-red-600 rounded-lg text-xs font-bold flex items-center space-x-1"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Reset DB</span>
            </button>
          </div>
        </div>

        {uploadResult && (
          <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-xs text-emerald-900">
            <strong>{uploadResult.entity}:</strong> Imported {uploadResult.imported_count} rows (Skipped {uploadResult.skipped_count} / Total {uploadResult.total_rows}).
          </div>
        )}
        {uploadError && (
          <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
            {uploadError}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          {[
            { key: 'products', title: '1. Product Master', tpl: '/api/v1/onboarding/templates/products.csv', file: 'products_template.csv' },
            { key: 'customers', title: '2. Customer Dealers', tpl: '/api/v1/onboarding/templates/customers.csv', file: 'customers_template.csv' },
            { key: 'inventory', title: '3. Godown Inventory', tpl: '/api/v1/onboarding/templates/inventory.csv', file: 'inventory_template.csv' },
          ].map(card => (
            <div key={card.key} className="p-4 bg-slate-50 border border-slate-200 rounded-xl space-y-2.5">
              <div className="font-black text-slate-900 text-sm">{card.title}</div>
              <a
                href={card.tpl}
                download={card.file}
                className="w-full py-2 bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-lg font-bold flex items-center justify-center space-x-1"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download Template</span>
              </a>
              <label className="w-full py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-bold flex items-center justify-center space-x-1.5 cursor-pointer">
                <Upload className="w-3.5 h-3.5" />
                <span>Upload CSV</span>
                <input
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleFileUpload(card.key, f);
                  }}
                />
              </label>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
