import { Pagination } from '../components/Pagination';
import { usePagedCollection } from '../hooks/usePagedCollection';
import React, { useState, useEffect } from 'react';
import {
  Building2, Users, KeyRound, Mic, Volume2,
  Server, CheckCircle2, AlertTriangle, Upload, Download,
  Trash2, Sparkles, Lock
} from 'lucide-react';
import { Warehouse, User, BusinessRule } from '../types';
import { speechManager } from '../services/speech';
import {
  loginUser,
  verifySession,
  fetchOnboardingStatus,
  uploadOnboardingCsv,
  loadSampleCatalog,
  resetDemoDatabase,
  downloadCsvTemplate,
  fetchBusinessRules,
  updateBusinessRules,
  fetchLearnedAliases,
  createLearnedAlias,
  revokeLearnedAlias,
} from '../services/api';

interface SettingsProps {
  warehouses: Warehouse[];
  users: User[];
  currentUser: User;
  onUserChange: (user: User, token?: string) => void;
  onSessionExpired: () => void;
}

export const Settings: React.FC<SettingsProps> = ({
  warehouses,
  users,
  currentUser,
  onUserChange,
  onSessionExpired,
}) => {
  const [testSpeechStatus, setTestSpeechStatus] = useState<string | null>(null);
  const [pinInputs, setPinInputs] = useState<Record<string, string>>({});
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);

  const [onboardingStatus, setOnboardingStatus] = useState<any>(null);
  const [uploadResult, setUploadResult] = useState<any>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [rules, setRules] = useState<BusinessRule | null>(null);
  const [rulesStatus, setRulesStatus] = useState<string | null>(null);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const { items: aliases, error: aliasesLoadError, pagination: aliasPages, reload: loadAliases, restart: firstAliases } = usePagedCollection(fetchLearnedAliases);
  const [aliasPhrase, setAliasPhrase] = useState('');
  const [aliasEntityId, setAliasEntityId] = useState('');
  const [aliasEntityType, setAliasEntityType] = useState<'PRODUCT' | 'CUSTOMER'>('PRODUCT');
  const [aliasError, setAliasError] = useState<string | null>(null);

  const speechSupported = speechManager.checkSupport();
  const isOwner = currentUser.role === 'owner';

  const loadOnboardingStatus = () => {
    fetchOnboardingStatus()
      .then(d => setOnboardingStatus(d))
      .catch(() => {});
  };

  useEffect(() => {
    loadOnboardingStatus();
    fetchBusinessRules()
      .then(r => setRules(r))
      .catch(() => {});
  }, []);

  const handleCreateAlias = async (e: React.FormEvent) => {
    e.preventDefault();
    setAliasError(null);
    const parsedId = Number(aliasEntityId);
    if (!aliasPhrase.trim() || !parsedId) {
      setAliasError('Enter both phrase and numeric target ID.');
      return;
    }
    try {
      await createLearnedAlias({
        entity_type: aliasEntityType,
        entity_id: parsedId,
        phrase: aliasPhrase.trim(),
        source: 'OWNER_CURATED',
      });
      setAliasPhrase('');
      setAliasEntityId('');
      firstAliases();
    } catch (err: any) {
      setAliasError(err.message || 'Failed to add alias');
    }
  };

  const handleRevokeAlias = async (aliasId: number) => {
    setAliasError(null);
    try {
      await revokeLearnedAlias(aliasId);
      loadAliases();
    } catch (err: any) {
      setAliasError(err.message || 'Failed to revoke alias');
    }
  };

  const handleSaveRules = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rules) return;
    setRulesError(null);
    setRulesStatus(null);
    try {
      const updated = await updateBusinessRules({
        routine_max_order_amount: Number(rules.routine_max_order_amount),
        allowed_routine_tiers: rules.allowed_routine_tiers,
        credit_breach_requires_approval: rules.credit_breach_requires_approval,
        max_discount_pct: Number(rules.max_discount_pct),
        allow_partial_fulfillment: rules.allow_partial_fulfillment,
        approval_expiry_hours: Number(rules.approval_expiry_hours),
        max_stock_age_hours: Number(rules.max_stock_age_hours),
      });
      setRules(updated);
      setRulesStatus(`Policy saved as v${updated.version}`);
    } catch (err: any) {
      setRulesError(err.message || 'Failed to save rules');
    }
  };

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
      setAuthError(`Enter security PIN for ${u.username}.`);
      return;
    }
    try {
      const res = await loginUser(u.username, pin);
      setPinInputs(prev => ({ ...prev, [u.username]: '' }));
      onUserChange(res.user, res.token);
      setAuthMessage(`Authenticated as ${res.user.full_name} (${res.user.role.toUpperCase()})`);
    } catch (err: any) {
      setAuthError(err.message || 'Authentication failed');
    }
  };

  const handleVerifySession = async () => {
    setAuthError(null);
    setAuthMessage(null);
    try {
      const res = await verifySession();
      setAuthMessage(`Active session verified for ${res.user.full_name} (${res.user.role.toUpperCase()})`);
    } catch (err: any) {
      setAuthError(err.message || 'Session expired');
      onSessionExpired();
    }
  };

  const handleFileUpload = async (endpoint: string, file: File) => {
    setIsProcessing(true);
    setUploadError(null);
    setUploadResult(null);
    try {
      const data = await uploadOnboardingCsv(endpoint, file);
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
      await loadSampleCatalog();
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
    if (!window.confirm('Kya aap sure hain? Yeh demo inventory/orders saaf karega (audit logs safe rahenge).')) {
      return;
    }
    setIsProcessing(true);
    setUploadError(null);
    try {
      await resetDemoDatabase();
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
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <h1 className="text-xl font-black text-slate-900">System Configuration & Master Settings</h1>
        <p className="text-xs text-slate-500 mt-1">
          Multi-godown operations, authenticated role-based profiles, voice engine diagnostics, and CSV data onboarding
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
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

        {/* Role Authentication & Session (No plaintext PIN exposure) */}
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
                      Username: {u.username} • Argon2id Protected
                    </div>
                  </div>

                  <div className="flex items-center space-x-1.5">
                    <input
                      type="password"
                      value={pinInputs[u.username] || ''}
                      onChange={(e) => setPinInputs(prev => ({ ...prev, [u.username]: e.target.value }))}
                      placeholder="PIN"
                      aria-label={`PIN for ${u.username}`}
                      className="w-20 bg-white border border-slate-200 rounded-lg px-2 py-1.5 font-mono text-xs text-center"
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
            <h2 className="text-sm font-bold text-slate-900">Architecture & Security Posture</h2>
          </div>

          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-100">
              <span className="text-slate-600">Credential Hashing:</span>
              <span className="font-bold text-emerald-700">Argon2id + Signed Session Tokens</span>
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

      {/* CSV Setup & Catalog Onboarding (Owner-Only Write Actions) */}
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
              {isOwner
                ? 'Download CSV templates or import products, dealers, and godown stock balances.'
                : 'Owner role required to import CSV masters or reset demo data.'}
            </p>
          </div>
          {isOwner && (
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
                <span>Reset Demo DB</span>
              </button>
            </div>
          )}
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

        {isOwner && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            {[
              { key: 'products', title: '1. Product Master', file: 'products.csv' },
              { key: 'customers', title: '2. Customer Dealers', file: 'customers.csv' },
              { key: 'inventory', title: '3. Godown Inventory', file: 'inventory.csv' },
            ].map(card => (
              <div key={card.key} className="p-4 bg-slate-50 border border-slate-200 rounded-xl space-y-2.5">
                <div className="font-black text-slate-900 text-sm">{card.title}</div>
                <button
                  onClick={() => downloadCsvTemplate(card.file)}
                  className="w-full py-2 bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-lg font-bold flex items-center justify-center space-x-1"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download Template</span>
                </button>
                <label className="w-full py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-bold flex items-center justify-center space-x-1.5 cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  <span>Upload CSV</span>
                  <input
                    type="file"
                    accept=".csv"
                    data-testid={`csv-upload-${card.key}`}
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleFileUpload(card.key, f);
                      e.currentTarget.value = '';
                    }}
                  />
                </label>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Risk & Approval Business Rules (Owner-Editable Policy) */}
      {rules && (
        <form onSubmit={handleSaveRules} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Owner Risk & Business Policy Rules</h2>
              <p className="text-xs text-slate-500">
                Active Policy Version: <strong className="font-mono">v{rules.version}</strong> • Controls 3-way risk routing
              </p>
            </div>
            {rulesStatus && <span className="text-xs font-bold text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-lg">{rulesStatus}</span>}
            {rulesError && <span className="text-xs font-bold text-red-700 bg-red-50 px-2.5 py-1 rounded-lg">{rulesError}</span>}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <label className="block space-y-1">
              <span className="font-bold text-slate-600">Routine Order Cap (₹)</span>
              <input
                type="number"
                disabled={!isOwner}
                value={rules.routine_max_order_amount}
                onChange={(e) => setRules({ ...rules, routine_max_order_amount: Number(e.target.value) })}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-bold text-slate-600">Allowed Routine Tiers</span>
              <input
                type="text"
                disabled={!isOwner}
                value={rules.allowed_routine_tiers}
                onChange={(e) => setRules({ ...rules, allowed_routine_tiers: e.target.value })}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-bold text-slate-600">Approval Expiry (Hours)</span>
              <input
                type="number"
                disabled={!isOwner}
                value={rules.approval_expiry_hours}
                onChange={(e) => setRules({ ...rules, approval_expiry_hours: Number(e.target.value) })}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-bold text-slate-600">Max Stock Age (Hours)</span>
              <input
                type="number"
                disabled={!isOwner}
                value={rules.max_stock_age_hours}
                onChange={(e) => setRules({ ...rules, max_stock_age_hours: Number(e.target.value) })}
                className="w-full bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-100 text-xs">
            <div className="flex flex-wrap gap-4">
              <label className="inline-flex items-center space-x-2">
                <input
                  type="checkbox"
                  disabled={!isOwner}
                  checked={rules.credit_breach_requires_approval}
                  onChange={(e) => setRules({ ...rules, credit_breach_requires_approval: e.target.checked })}
                />
                <span className="font-semibold text-slate-700">Credit breach requires Owner approval</span>
              </label>
              <label className="inline-flex items-center space-x-2">
                <input
                  type="checkbox"
                  disabled={!isOwner}
                  checked={rules.allow_partial_fulfillment}
                  onChange={(e) => setRules({ ...rules, allow_partial_fulfillment: e.target.checked })}
                />
                <span className="font-semibold text-slate-700">Allow partial fulfillment suggestions</span>
              </label>
            </div>
            {isOwner && (
              <button
                type="submit"
                className="px-4 py-2 bg-slate-900 hover:bg-slate-800 text-white rounded-lg font-bold"
              >
                Save Policy Rules
              </button>
            )}
          </div>
        </form>
      )}

      {/* Learned Wholesale Aliases */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <h3 className="text-lg font-bold text-slate-900 flex items-center space-x-2">
              <Sparkles className="w-5 h-5 text-emerald-600" />
              <span>Learned Wholesale Aliases</span>
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Tenant-scoped informal trade names verified by confirmation or owner curation. Competing targets are automatically flagged as conflicting.
            </p>
          </div>
          <span className="text-xs font-bold px-2.5 py-1 rounded bg-slate-100 text-slate-700">
            {aliases.filter(a => a.status === 'ACTIVE').length} Active on page
          </span>
        </div>

        {(aliasError || aliasesLoadError) && (
          <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
            {aliasError || aliasesLoadError}
          </div>
        )}

        <form onSubmit={handleCreateAlias} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
          <select
            value={aliasEntityType}
            onChange={(e) => setAliasEntityType(e.target.value as 'PRODUCT' | 'CUSTOMER')}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
          >
            <option value="PRODUCT">Product</option>
            <option value="CUSTOMER">Customer</option>
          </select>
          <input
            type="number"
            placeholder="Target ID"
            value={aliasEntityId}
            onChange={(e) => setAliasEntityId(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
          />
          <input
            type="text"
            placeholder="Informal phrase (e.g. thanda gol 18w)"
            value={aliasPhrase}
            onChange={(e) => setAliasPhrase(e.target.value)}
            className="bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-900"
          />
          <button
            type="submit"
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold"
          >
            Add Verified Alias
          </button>
        </form>

        {aliases.length > 0 ? (
          <div className="divide-y divide-slate-100 border border-slate-100 rounded-lg overflow-hidden">
            {aliases.map((alias) => (
              <div key={alias.id} className="px-3 py-2 flex items-center justify-between gap-3 text-xs bg-white">
                <div className="min-w-0">
                  <div className="font-bold text-slate-800 truncate">
                    &ldquo;{alias.phrase_normalized}&rdquo; &rarr; {alias.entity_type} #{alias.entity_id}
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {alias.source} &bull; {alias.confidence_count} confirmation(s)
                    {alias.conflict_note ? ` • ${alias.conflict_note}` : ''}
                  </div>
                </div>
                <div className="flex items-center space-x-2 shrink-0">
                  <span
                    className={`px-2 py-0.5 rounded font-bold text-[10px] ${
                      alias.status === 'ACTIVE'
                        ? 'bg-emerald-100 text-emerald-800'
                        : alias.status === 'CONFLICTING'
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {alias.status}
                  </span>
                  {isOwner && alias.status !== 'REVOKED' && (
                    <button
                      type="button"
                      onClick={() => handleRevokeAlias(alias.id)}
                      className="px-2 py-1 text-[11px] font-bold text-red-700 bg-red-50 hover:bg-red-100 rounded"
                    >
                      Revoke
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">No learned aliases recorded yet.</p>
        )}
        <Pagination label="Alias pages" {...aliasPages} />
      </div>
    </div>
  );
};
