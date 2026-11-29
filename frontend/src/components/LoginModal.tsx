import React, { useRef, useState } from 'react';
import {
  Lock, Mic, X, KeyRound, ShieldCheck, CheckCircle2,
  ArrowRight, Zap, Building2, FileSpreadsheet, UserCheck
} from 'lucide-react';
import { User } from '../types';
import { loginUser } from '../services/api';

interface LoginModalProps {
  users: User[];
  isOpen: boolean;
  canClose?: boolean;
  onClose?: () => void;
  onAuthenticated: (user: User) => void;
  sessionExpired?: boolean;
}

const PORTAL_PROFILES = [
  {
    username: 'operator',
    title: 'Counter Operator',
    subtitle: 'Voice & WhatsApp Order Desk',
    persona: 'Ramesh Sharma • Bawana & Bhagirath Palace',
    badge: 'Counter Desk • Voice',
    icon: Mic,
    accent: 'from-blue-600 to-indigo-700',
    border: 'border-blue-200 hover:border-blue-500 hover:shadow-blue-500/10',
    activeRing: 'ring-2 ring-blue-600 border-blue-500 shadow-lg shadow-blue-500/10',
    bgPill: 'bg-blue-50 text-blue-700 border-blue-200',
    highlights: ['Hinglish & Hindi Voice Orders', 'Live Godown Stock Check', 'Paper Slip OCR & WhatsApp'],
  },
  {
    username: 'owner',
    title: 'Business Owner',
    subtitle: 'Credit Exceptions & Risk Rules',
    persona: 'Vikram Aggarwal • Managing Director',
    badge: 'Owner • Approvals',
    icon: Building2,
    accent: 'from-emerald-600 to-teal-700',
    border: 'border-emerald-200 hover:border-emerald-500 hover:shadow-emerald-500/10',
    activeRing: 'ring-2 ring-emerald-600 border-emerald-500 shadow-lg shadow-emerald-500/10',
    bgPill: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    highlights: ['Credit Breach Approvals', 'Risk Policy & Alias Rules', 'Live Pilot KPI Scorecard'],
  },
  {
    username: 'accountant',
    title: 'Chief Accountant',
    subtitle: 'Tally Prime XML & Reconciliation',
    persona: 'Suresh Jain • Accounts & GST Audit',
    badge: 'Accounts • Tally',
    icon: FileSpreadsheet,
    accent: 'from-amber-600 to-orange-700',
    border: 'border-amber-200 hover:border-amber-500 hover:shadow-amber-500/10',
    activeRing: 'ring-2 ring-amber-600 border-amber-500 shadow-lg shadow-amber-500/10',
    bgPill: 'bg-amber-50 text-amber-700 border-amber-200',
    highlights: ['IGST / CGST+SGST XML Sync', 'Ledger & Queue Recovery', 'Immutable Audit Trail'],
  },
];

export const LoginModal: React.FC<LoginModalProps> = ({
  users,
  isOpen,
  canClose = false,
  onClose,
  onAuthenticated,
  sessionExpired = false,
}) => {
  const [selectedUsername, setSelectedUsername] = useState<string>(users[0]?.username || 'operator');
  const [pin, setPin] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const pinInputRef = useRef<HTMLInputElement | null>(null);

  if (!isOpen) return null;

  const effectiveUsername = users.length > 0
    ? (users.some(u => u.username === selectedUsername) ? selectedUsername : users[0].username)
    : (selectedUsername.trim() || 'operator');

  const handleSelectPortalCard = (username: string) => {
    setSelectedUsername(username);
    setError(null);
    pinInputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => pinInputRef.current?.focus(), 180);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!pin.trim()) {
      setError('Please enter your PIN.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await loginUser(effectiveUsername, pin.trim());
      setPin('');
      onAuthenticated(res.user);
      onClose?.();
    } catch (err: any) {
      setError(err.message || 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  const authForm = (
    <form onSubmit={handleSubmit} className="space-y-4 text-xs">
      <div>
        <label htmlFor="login-account" className="font-bold text-slate-700 block mb-1.5">
          {users.length > 0 ? 'Select Account / Role' : 'Staff Username'}
        </label>
        {users.length > 0 ? (
          <select
            id="login-account"
            value={effectiveUsername}
            onChange={(e) => setSelectedUsername(e.target.value)}
            className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-colors"
          >
            {users.map(u => (
              <option key={u.id} value={u.username}>
                {u.full_name} ({u.role.toUpperCase()})
              </option>
            ))}
          </select>
        ) : (
          <input
            id="login-account"
            type="text"
            value={selectedUsername}
            onChange={(e) => setSelectedUsername(e.target.value)}
            placeholder="Enter username (e.g. operator)"
            className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-colors"
          />
        )}
      </div>

      <div>
        <label htmlFor="login-pin" className="font-bold text-slate-700 block mb-1.5">
          Security PIN
        </label>
        <div className="relative">
          <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
          <input
            ref={pinInputRef}
            id="login-pin"
            type="password"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            placeholder="Enter PIN"
            className="w-full bg-slate-50 border border-slate-200 rounded-xl pl-9 pr-3 py-2.5 text-sm font-mono font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-colors"
          />
        </div>
      </div>

      <button
        type="submit"
        disabled={submitting}
        className="w-full py-3 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white font-black text-sm rounded-xl flex items-center justify-center space-x-2 shadow-sm shadow-blue-600/20 transition-all"
      >
        <Lock className="w-4 h-4" />
        <span>{submitting ? 'Authenticating...' : 'Authenticate & Continue'}</span>
      </button>
    </form>
  );

  // Role-switch modal overlay when user is already signed in
  if (canClose) {
    return (
      <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
        <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6 space-y-5">
          <div className="flex items-start justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center space-x-2.5">
              <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center">
                <Mic className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-lg font-black text-slate-900">MandiFlow OS Sign In</h2>
                <p className="text-xs text-slate-500">Authenticated Role Switch</p>
              </div>
            </div>
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                aria-label="Close login dialog"
                className="p-1.5 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            )}
          </div>
          {sessionExpired && (
            <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 font-bold">
              Your session expired or was revoked. Any active voice draft is preserved — sign in to continue.
            </div>
          )}
          {error && (
            <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
              {error}
            </div>
          )}
          {authForm}
        </div>
      </div>
    );
  }

  // Full-Page Jeevika-Style Role Portal Login Experience
  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-50/90 font-sans">
      {/* Jeevika-style Soft Ambient Orbs */}
      <div className="fixed top-[-12%] right-[-10%] w-[560px] h-[560px] bg-blue-100/75 rounded-full blur-[120px] pointer-events-none" />
      <div className="fixed bottom-[-12%] left-[-10%] w-[560px] h-[560px] bg-indigo-100/60 rounded-full blur-[120px] pointer-events-none" />

      <div className="relative z-10 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-12 space-y-8">
        {/* Centered Header */}
        <div className="text-center space-y-3 max-w-2xl mx-auto">
          <div className="inline-flex items-center gap-2 px-3.5 py-1 bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-200/80 rounded-full text-blue-800 text-[11px] font-black tracking-wide shadow-xs">
            <Zap className="w-3.5 h-3.5 text-blue-600 fill-blue-600" />
            <span>MANDIFLOW OS • VOICE-FIRST WHOLESALE PORTAL</span>
          </div>

          <h1 className="text-3xl sm:text-4xl lg:text-5xl font-black text-slate-900 tracking-tight leading-tight">
            Select a Wholesale Role to Enter
          </h1>
          <p className="text-slate-600 text-sm sm:text-base leading-relaxed">
            Choose your operational workspace below and authenticate with your PIN to execute orders, check godown stock, or sync Tally Prime XML.
          </p>
        </div>

        {/* 3 JEEVIKA-STYLE ROLE PORTAL CARDS */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {PORTAL_PROFILES.map((portal) => {
            const Icon = portal.icon;
            const isSelected = effectiveUsername === portal.username;
            return (
              <div
                key={portal.username}
                onClick={() => handleSelectPortalCard(portal.username)}
                className={`relative group bg-white/95 backdrop-blur-md rounded-2xl border p-6 shadow-md hover:shadow-xl transition-all duration-300 flex flex-col justify-between cursor-pointer active:scale-[0.99] ${
                  isSelected ? portal.activeRing : portal.border
                }`}
              >
                <div className="space-y-4">
                  <div className="flex items-start justify-between">
                    <div className={`w-12 h-12 rounded-xl bg-gradient-to-br ${portal.accent} flex items-center justify-center text-white shadow-md group-hover:scale-105 transition-transform`}>
                      <Icon className="w-6 h-6" />
                    </div>
                    <span className={`text-[10px] font-black uppercase tracking-wider px-2.5 py-1 rounded-md border ${portal.bgPill}`}>
                      {portal.badge}
                    </span>
                  </div>

                  <div>
                    <h3 className="text-lg font-black text-slate-900 tracking-tight group-hover:text-blue-600 transition-colors">
                      {portal.title}
                    </h3>
                    <p className="text-xs font-semibold text-slate-500 mt-0.5">
                      {portal.subtitle}
                    </p>
                    <div className="mt-2.5 py-1.5 px-2.5 bg-slate-50 border border-slate-100 rounded-lg text-xs font-medium text-slate-700 flex items-center gap-1.5">
                      <div className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse shrink-0" />
                      <span className="truncate">{portal.persona}</span>
                    </div>
                  </div>

                  <div className="space-y-1.5 pt-1">
                    {portal.highlights.map((h, i) => (
                      <div key={i} className="flex items-center gap-2 text-xs text-slate-600">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                        <span>{h}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="mt-5 pt-3.5 border-t border-slate-100 flex items-center justify-between text-xs font-black text-blue-700">
                  <span className="flex items-center gap-1.5">
                    {isSelected ? <UserCheck className="w-4 h-4 text-emerald-600" /> : null}
                    <span>{isSelected ? 'Selected for Sign In' : `Select ${portal.title}`}</span>
                  </span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom Split Section: Editorial Illustration + PIN Sign-In Card */}
        <div className="bg-white/95 backdrop-blur-md rounded-3xl border border-slate-200 shadow-lg overflow-hidden grid grid-cols-1 lg:grid-cols-12">
          <div className="hidden lg:flex lg:col-span-7 flex-col justify-between p-6 bg-gradient-to-br from-blue-50/60 via-white to-slate-50 border-r border-slate-200">
            <div className="rounded-2xl overflow-hidden border border-slate-200 bg-white shadow-xs">
              <img
                src="/images/login-hero.jpg"
                alt="MandiFlow OS Delhi NCR electrical wholesale warehouse and voice terminal"
                className="w-full h-60 object-cover object-center"
              />
            </div>
            <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
              <span className="font-bold text-slate-700">Speak Naturally. Execute Reliably.</span>
              <span className="flex items-center gap-1 font-semibold text-emerald-700">
                <ShieldCheck className="w-4 h-4" />
                Argon2id + Tenant Isolated
              </span>
            </div>
          </div>

          <div className="lg:col-span-5 p-6 sm:p-8 flex flex-col justify-center bg-white space-y-4">
            <div className="flex items-center space-x-2.5 border-b border-slate-100 pb-3">
              <div className="w-9 h-9 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-sm">
                <Mic className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-lg font-black text-slate-900">MandiFlow OS Sign In</h2>
                <p className="text-xs text-slate-500">Enter your Security PIN to continue</p>
              </div>
            </div>

            {sessionExpired && (
              <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 font-bold">
                Your session expired or was revoked. Any active voice draft is preserved — sign in to continue.
              </div>
            )}

            {error && (
              <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold">
                {error}
              </div>
            )}

            {authForm}
          </div>
        </div>
      </div>
    </div>
  );
};
