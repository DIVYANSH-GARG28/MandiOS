import React, { useRef, useState } from 'react';
import {
  Lock, Mic, X, KeyRound, ShieldCheck, CheckCircle2,
  ArrowRight, Building2, FileSpreadsheet, UserCheck,
  Boxes, ShoppingCart, Sparkles, ArrowDown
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
    badge: 'Counter Desk',
    icon: Mic,
    iconBg: 'bg-blue-50 text-blue-600 border-blue-200/70',
    border: 'border-slate-900/[0.08] hover:border-blue-400/70',
    activeRing: 'ring-2 ring-blue-600 border-blue-500 shadow-[0_12px_32px_-8px_rgba(37,99,235,0.18)]',
    bgPill: 'bg-blue-50 text-blue-700',
    highlights: ['Hinglish & Hindi Voice Orders', 'Live Godown Stock Check', 'Paper Slip OCR & WhatsApp'],
  },
  {
    username: 'owner',
    title: 'Business Owner',
    subtitle: 'Credit Exceptions & Risk Rules',
    persona: 'Vikram Aggarwal • Managing Director',
    badge: 'Owner',
    icon: Building2,
    iconBg: 'bg-emerald-50 text-emerald-600 border-emerald-200/70',
    border: 'border-slate-900/[0.08] hover:border-emerald-400/70',
    activeRing: 'ring-2 ring-emerald-600 border-emerald-500 shadow-[0_12px_32px_-8px_rgba(22,163,74,0.18)]',
    bgPill: 'bg-emerald-50 text-emerald-700',
    highlights: ['Credit Breach Approvals', 'Risk Policy & Alias Rules', 'Live Pilot KPI Scorecard'],
  },
  {
    username: 'accountant',
    title: 'Chief Accountant',
    subtitle: 'Tally Prime XML & Reconciliation',
    persona: 'Suresh Jain • Accounts & GST Audit',
    badge: 'Accounts',
    icon: FileSpreadsheet,
    iconBg: 'bg-amber-50 text-amber-600 border-amber-200/70',
    border: 'border-slate-900/[0.08] hover:border-amber-400/70',
    activeRing: 'ring-2 ring-amber-600 border-amber-500 shadow-[0_12px_32px_-8px_rgba(217,119,6,0.18)]',
    bgPill: 'bg-amber-50 text-amber-700',
    highlights: ['IGST / CGST+SGST XML Sync', 'Ledger & Queue Recovery', 'Immutable Audit Trail'],
  },
];

const JOURNEY_STEPS = [
  { step: '01', title: 'Speak or Upload', desc: 'Hinglish voice, WhatsApp list, or handwritten slip', icon: Mic },
  { step: '02', title: 'Clarify & Match', desc: 'Zero-guess SKU resolution & Hindi fractions', icon: Sparkles },
  { step: '03', title: 'Verify Stock & Credit', desc: 'Atomic godown CAS & dealer limit check', icon: Boxes },
  { step: '04', title: 'Confirm & Tally Sync', desc: 'Physical button commit & GST XML export', icon: ShoppingCart },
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

  const scrollToSection = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const handleSelectPortalCard = (username: string) => {
    setSelectedUsername(username);
    setError(null);
    pinInputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => pinInputRef.current?.focus(), 200);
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
        <label htmlFor="login-account" className="font-semibold text-slate-700 block mb-1.5">
          {users.length > 0 ? 'Select Account / Role' : 'Staff Username'}
        </label>
        {users.length > 0 ? (
          <select
            id="login-account"
            value={effectiveUsername}
            onChange={(e) => setSelectedUsername(e.target.value)}
            className="w-full bg-[#F4F6F9] border border-slate-900/[0.08] rounded-xl px-3.5 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600 focus:bg-white transition-colors"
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
            className="w-full bg-[#F4F6F9] border border-slate-900/[0.08] rounded-xl px-3.5 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600 focus:bg-white transition-colors"
          />
        )}
      </div>

      <div>
        <label htmlFor="login-pin" className="font-semibold text-slate-700 block mb-1.5">
          Security PIN
        </label>
        <div className="relative">
          <KeyRound className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            ref={pinInputRef}
            id="login-pin"
            type="password"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            placeholder="Enter PIN"
            className="w-full bg-[#F4F6F9] border border-slate-900/[0.08] rounded-xl pl-10 pr-3.5 py-2.5 text-sm font-mono font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-600 focus:bg-white transition-colors"
          />
        </div>
      </div>

      <button
        type="submit"
        disabled={submitting}
        className="w-full py-3 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white font-semibold text-sm rounded-xl flex items-center justify-center space-x-2 shadow-sm shadow-blue-600/20 transition-all active:scale-[0.99]"
      >
        <Lock className="w-4 h-4" />
        <span>{submitting ? 'Authenticating...' : 'Authenticate & Continue'}</span>
      </button>
    </form>
  );

  // Role-switch modal overlay when user is already signed in
  if (canClose) {
    return (
      <div className="fixed inset-0 z-50 bg-slate-900/30 backdrop-blur-sm flex items-center justify-center p-4">
        <div className="bg-white rounded-2xl border border-slate-900/[0.08] shadow-2xl max-w-md w-full p-6 space-y-5">
          <div className="flex items-start justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center space-x-2.5">
              <div className="w-9 h-9 rounded-xl bg-blue-600 text-white flex items-center justify-center">
                <Mic className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-base font-bold text-slate-900">MandiFlow OS Sign In</h2>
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
            <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 font-semibold">
              Your session expired or was revoked. Any active voice draft is preserved — sign in to continue.
            </div>
          )}
          {error && (
            <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-semibold">
              {error}
            </div>
          )}
          {authForm}
        </div>
      </div>
    );
  }

  // Natural Apple-crafted Light Landing + Role Portal Login Experience
  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[#F4F6F9] text-[#0F172A] font-sans scroll-smooth">
      {/* Frosted Sticky Header */}
      <header className="sticky top-0 z-30 bg-[#F4F6F9]/85 backdrop-blur-xl border-b border-slate-900/[0.06]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-sm shadow-blue-600/20">
              <Mic className="w-4 h-4" />
            </div>
            <div className="flex items-center space-x-1.5">
              <span className="font-bold text-base text-slate-900 tracking-tight">MandiFlow</span>
              <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-md bg-blue-50 text-blue-700 border border-blue-200/70">OS</span>
            </div>
          </div>

          <nav className="hidden md:flex items-center space-x-7 text-xs font-semibold text-slate-600">
            <button type="button" onClick={() => scrollToSection('mf-journey')} className="hover:text-slate-900 transition-colors">
              Workflow
            </button>
            <button type="button" onClick={() => scrollToSection('mf-workspaces')} className="hover:text-slate-900 transition-colors">
              Workspaces
            </button>
            <button type="button" onClick={() => scrollToSection('mf-signin')} className="hover:text-slate-900 transition-colors">
              Sign In
            </button>
          </nav>

          <button
            type="button"
            onClick={() => scrollToSection('mf-workspaces')}
            className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition-all"
          >
            <span>Enter Workspace</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      {/* Section 1: Clean Apple Editorial Hero */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-20 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
        <div className="lg:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white border border-slate-900/[0.08] shadow-2xs text-slate-700 text-xs font-medium">
            <span className="w-2 h-2 rounded-full bg-emerald-500" />
            <span>Voice-first wholesale execution for Delhi NCR</span>
          </div>

          <h1 className="text-4xl sm:text-5xl lg:text-[54px] font-bold text-slate-900 tracking-[-0.03em] leading-[1.06]">
            Wholesale,<br />
            finally <span className="text-blue-600">connected.</span>
          </h1>

          <p className="text-slate-600 text-base sm:text-lg max-w-lg leading-relaxed">
            Speak naturally in Hinglish or Hindi. Convert counter orders, WhatsApp lists, and handwritten slips into verified sales orders with atomic stock &amp; Tally Prime XML sync.
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              onClick={() => scrollToSection('mf-workspaces')}
              className="inline-flex items-center space-x-2 px-6 py-3.5 rounded-full bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold shadow-sm shadow-blue-600/20 transition-all"
            >
              <span>Select Role &amp; Sign In</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => scrollToSection('mf-journey')}
              className="inline-flex items-center space-x-2 px-5 py-3.5 rounded-full bg-white hover:bg-slate-50 border border-slate-900/[0.08] text-slate-700 text-sm font-semibold shadow-2xs transition-all"
            >
              <span>See 4-Step Flow</span>
              <ArrowDown className="w-4 h-4 text-slate-400" />
            </button>
          </div>

          <div className="flex items-center space-x-2 text-xs text-slate-500 font-medium pt-1">
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
            <span>Deterministic stock CAS • Speech alone never commits financial orders</span>
          </div>
        </div>

        {/* Tactile Hardware-Framed Illustration */}
        <div className="lg:col-span-6">
          <div className="rounded-[26px] p-2.5 bg-white shadow-[0_24px_60px_-15px_rgba(15,23,42,0.12)] ring-1 ring-slate-900/[0.06]">
            <div className="rounded-[18px] overflow-hidden bg-[#F8FAFC]">
              <img
                src="/images/login-hero.jpg"
                alt="MandiFlow OS Delhi NCR electrical wholesale warehouse and voice terminal"
                className="w-full h-72 sm:h-80 object-cover object-center"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Subtle Metric Strip */}
      <div className="border-y border-slate-900/[0.06] bg-white/70">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 grid grid-cols-2 md:grid-cols-4 gap-6 text-center">
          <div>
            <div className="text-2xl font-bold text-slate-900 tabular-nums">8</div>
            <div className="text-xs font-medium text-slate-500 mt-0.5">Connected Workspaces</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-slate-900 tabular-nums">3</div>
            <div className="text-xs font-medium text-slate-500 mt-0.5">Intake Channels (Voice / WA / OCR)</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-slate-900 tabular-nums">3</div>
            <div className="text-xs font-medium text-slate-500 mt-0.5">Languages (Hinglish / Hindi / EN)</div>
          </div>
          <div>
            <div className="text-2xl font-bold text-blue-600 tabular-nums">100%</div>
            <div className="text-xs font-medium text-slate-500 mt-0.5">Atomic Stock &amp; Credit Guard</div>
          </div>
        </div>
      </div>

      {/* Section 2: 4-Step Smooth-Scroll Journey */}
      <section id="mf-journey" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 space-y-8">
        <div className="max-w-xl space-y-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-blue-600">Order Execution Without Gaps</span>
          <h2 className="text-2xl sm:text-3xl font-bold text-slate-900 tracking-[-0.02em]">
            One platform. Every stage from voice to Tally.
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {JOURNEY_STEPS.map((s) => {
            const Icon = s.icon;
            return (
              <div key={s.step} className="apple-card rounded-2xl p-5 hover:-translate-y-0.5 transition-all duration-200">
                <div className="flex items-center justify-between mb-4">
                  <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
                    <Icon className="w-5 h-5" />
                  </div>
                  <span className="text-xs font-semibold text-slate-300 tabular-nums">{s.step}</span>
                </div>
                <h3 className="text-sm font-bold text-slate-900">{s.title}</h3>
                <p className="text-xs text-slate-500 mt-1.5 leading-relaxed">{s.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 3: Calm Role Portal Cards + PIN Sign-In */}
      <section id="mf-workspaces" className="border-t border-slate-900/[0.06] bg-white/50 py-16">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-10">
          <div className="text-center space-y-2.5 max-w-2xl mx-auto">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-blue-600">
              Role-Based Workspace Access
            </span>
            <h2 className="text-3xl sm:text-4xl font-bold text-slate-900 tracking-[-0.02em]">
              Select Your Wholesale Role to Sign In
            </h2>
            <p className="text-sm text-slate-500">
              Choose a role card below to pre-select your workspace, then enter your Security PIN.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {PORTAL_PROFILES.map((portal) => {
              const Icon = portal.icon;
              const isSelected = effectiveUsername === portal.username;
              return (
                <div
                  key={portal.username}
                  onClick={() => handleSelectPortalCard(portal.username)}
                  className={`group apple-card rounded-2xl p-6 transition-all duration-200 flex flex-col justify-between cursor-pointer hover:-translate-y-0.5 ${
                    isSelected ? portal.activeRing : portal.border
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-start justify-between">
                      <div className={`w-11 h-11 rounded-xl border flex items-center justify-center ${portal.iconBg}`}>
                        <Icon className="w-5 h-5" />
                      </div>
                      <span className={`text-[10px] font-semibold uppercase tracking-wider px-2.5 py-1 rounded-full ${portal.bgPill}`}>
                        {portal.badge}
                      </span>
                    </div>

                    <div>
                      <h3 className="text-base font-bold text-slate-900 tracking-tight group-hover:text-blue-600 transition-colors">
                        {portal.title}
                      </h3>
                      <p className="text-xs text-slate-500 mt-0.5">{portal.subtitle}</p>
                      <div className="mt-3 py-1.5 px-2.5 bg-[#F4F6F9] rounded-lg text-xs font-medium text-slate-700 flex items-center gap-2">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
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

                  <div className="mt-5 pt-3.5 border-t border-slate-100 flex items-center justify-between text-xs font-semibold text-blue-600">
                    <span className="flex items-center gap-1.5">
                      {isSelected ? <UserCheck className="w-4 h-4 text-emerald-600" /> : null}
                      <span>{isSelected ? 'Selected for Sign In' : `Select ${portal.title}`}</span>
                    </span>
                    <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
                  </div>
                </div>
              );
            })}
          </div>

          {/* Clean Sign-In Card */}
          <div id="mf-signin" className="max-w-md mx-auto apple-card rounded-2xl p-6 sm:p-8 space-y-5">
            <div className="flex items-center space-x-3 border-b border-slate-100 pb-3">
              <div className="w-9 h-9 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-xs">
                <Mic className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-base font-bold text-slate-900">MandiFlow OS Sign In</h2>
                <p className="text-xs text-slate-500">Enter your Security PIN to launch workspace</p>
              </div>
            </div>

            {sessionExpired && (
              <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 font-semibold">
                Your session expired or was revoked. Any active voice draft is preserved — sign in to continue.
              </div>
            )}

            {error && (
              <div className="p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-semibold">
                {error}
              </div>
            )}

            {authForm}
          </div>
        </div>
      </section>

      <footer className="bg-[#F4F6F9] border-t border-slate-900/[0.06] py-6 px-4 text-center text-xs text-slate-500">
        <span className="font-semibold text-slate-800">MandiFlow OS</span> • Delhi NCR Lighting &amp; Electrical Wholesale Platform
      </footer>
    </div>
  );
};
