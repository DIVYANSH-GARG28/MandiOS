import React, { useRef, useState } from 'react';
import {
  Lock, Mic, X, KeyRound, ShieldCheck, CheckCircle2,
  ArrowRight, Zap, Building2, FileSpreadsheet, UserCheck,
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

  // Full Jeevika-Style Scrollable Landing + Role Portal Login Experience
  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[#F8FAFC] text-[#0F172A] font-sans scroll-smooth">
      {/* Sticky Jeevika-Style Top Navigation Bar */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center space-x-2.5">
            <div className="w-9 h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white shadow-md shadow-blue-600/20">
              <Mic className="w-5 h-5" />
            </div>
            <div>
              <span className="font-black text-lg text-slate-900 tracking-tight">MandiFlow</span>
              <span className="ml-1.5 text-[10px] font-black px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">OS</span>
            </div>
          </div>

          <nav className="hidden md:flex items-center space-x-7 text-xs font-bold text-slate-600">
            <button type="button" onClick={() => scrollToSection('mf-journey')} className="hover:text-blue-600 transition-colors">
              Workflow
            </button>
            <button type="button" onClick={() => scrollToSection('mf-workspaces')} className="hover:text-blue-600 transition-colors">
              Workspaces
            </button>
            <button type="button" onClick={() => scrollToSection('mf-signin')} className="hover:text-blue-600 transition-colors">
              Sign In
            </button>
          </nav>

          <button
            type="button"
            onClick={() => scrollToSection('mf-workspaces')}
            className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-black shadow-sm shadow-blue-600/20 transition-all hover:-translate-y-0.5"
          >
            <span>Enter Workspace</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      {/* Section 1: Jeevika-Style Hero with Full-Bleed Image Scrim + Floating Nodes */}
      <section className="relative isolate overflow-hidden border-b border-slate-200 bg-white">
        <div className="absolute inset-0 -z-10">
          <img
            src="/images/login-hero.jpg"
            alt="MandiFlow OS Delhi NCR electrical wholesale warehouse"
            className="w-full h-full object-cover object-center opacity-30"
          />
          <div className="absolute inset-0 bg-gradient-to-r from-[#F8FAFC] via-[#F8FAFC]/90 to-[#F8FAFC]/40" />
        </div>

        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-7 space-y-5">
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white border border-blue-200 shadow-xs text-blue-700 text-xs font-extrabold">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>Voice-first wholesale execution for Delhi NCR</span>
            </div>

            <h1 className="text-4xl sm:text-5xl lg:text-6xl font-black text-slate-900 tracking-tight leading-[1.08]">
              Wholesale,<br />
              finally <span className="text-blue-600">connected.</span>
            </h1>

            <p className="text-slate-600 text-base sm:text-lg max-w-xl leading-relaxed">
              Speak naturally in Hinglish or Hindi. Convert counter orders, WhatsApp lists, and handwritten slips into verified sales orders with atomic stock &amp; Tally Prime XML sync.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={() => scrollToSection('mf-workspaces')}
                className="inline-flex items-center space-x-2 px-6 py-3.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-black shadow-md shadow-blue-600/20 transition-all hover:-translate-y-0.5"
              >
                <span>Select Role &amp; Sign In</span>
                <ArrowRight className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('mf-journey')}
                className="inline-flex items-center space-x-2 px-5 py-3.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 text-sm font-bold transition-all"
              >
                <span>See 4-Step Flow</span>
                <ArrowDown className="w-4 h-4 text-blue-600" />
              </button>
            </div>

            <div className="flex items-center space-x-2 text-xs text-slate-500 font-semibold pt-1">
              <ShieldCheck className="w-4 h-4 text-emerald-600" />
              <span>Deterministic stock CAS • Speech alone never commits financial orders</span>
            </div>
          </div>

          {/* Floating Jeevika-style Visual Showcase Card */}
          <div className="lg:col-span-5 relative">
            <div className="rounded-3xl overflow-hidden border border-slate-200 bg-white shadow-xl">
              <img
                src="/images/login-hero.jpg"
                alt="Electrical wholesale inventory and voice terminal"
                className="w-full h-64 sm:h-72 object-cover object-center"
              />
              <div className="p-4 bg-white border-t border-slate-100 flex items-center justify-between text-xs">
                <div className="flex items-center space-x-2">
                  <span className="px-2.5 py-1 rounded-lg bg-blue-50 text-blue-700 font-black">Hinglish Voice</span>
                  <span className="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 font-black">Stock CAS</span>
                  <span className="px-2.5 py-1 rounded-lg bg-amber-50 text-amber-700 font-black">Tally XML</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Foundation Strip */}
      <div className="bg-white border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-5 grid grid-cols-2 md:grid-cols-4 gap-4 text-center">
          <div>
            <div className="text-2xl font-black text-blue-600">8</div>
            <div className="text-xs font-bold text-slate-500">Connected Workspaces</div>
          </div>
          <div>
            <div className="text-2xl font-black text-blue-600">3</div>
            <div className="text-xs font-bold text-slate-500">Intake Channels (Voice/WA/OCR)</div>
          </div>
          <div>
            <div className="text-2xl font-black text-blue-600">3</div>
            <div className="text-xs font-bold text-slate-500">Languages (Hinglish/Hindi/EN)</div>
          </div>
          <div>
            <div className="text-2xl font-black text-blue-600">1</div>
            <div className="text-xs font-bold text-slate-500">Atomic Order Pipeline</div>
          </div>
        </div>
      </div>

      {/* Section 2: 4-Step Smooth-Scroll Journey */}
      <section id="mf-journey" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 space-y-8">
        <div className="max-w-xl space-y-2">
          <span className="text-[11px] font-black uppercase tracking-wider text-blue-600">Order Execution Without Gaps</span>
          <h2 className="text-2xl sm:text-3xl font-black text-slate-900 tracking-tight">
            One platform. Every stage from voice to Tally.
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {JOURNEY_STEPS.map((s) => {
            const Icon = s.icon;
            return (
              <div key={s.step} className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all">
                <div className="flex items-center justify-between mb-3">
                  <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
                    <Icon className="w-5 h-5" />
                  </div>
                  <span className="text-xs font-black text-slate-300">{s.step}</span>
                </div>
                <h3 className="text-sm font-black text-slate-900">{s.title}</h3>
                <p className="text-xs text-slate-500 mt-1 leading-relaxed">{s.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 3: Jeevika-Style Role Portal Cards + PIN Sign-In */}
      <section id="mf-workspaces" className="relative bg-slate-50/90 border-t border-slate-200 py-14">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-10">
          <div className="text-center space-y-3 max-w-2xl mx-auto">
            <div className="inline-flex items-center gap-2 px-3.5 py-1 bg-blue-50 border border-blue-200 rounded-full text-blue-800 text-[11px] font-black tracking-wide">
              <Zap className="w-3.5 h-3.5 text-blue-600 fill-blue-600" />
              <span>ROLE-BASED WORKSPACE ACCESS</span>
            </div>
            <h2 className="text-3xl sm:text-4xl font-black text-slate-900 tracking-tight">
              Select Your Wholesale Role to Sign In
            </h2>
            <p className="text-sm text-slate-600">
              Click any role card below to pre-select your workspace, then enter your Security PIN.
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
                  className={`relative group bg-white rounded-2xl border p-6 shadow-md hover:shadow-xl transition-all duration-300 flex flex-col justify-between cursor-pointer active:scale-[0.99] ${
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
                      <p className="text-xs font-semibold text-slate-500 mt-0.5">{portal.subtitle}</p>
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

          {/* Sign-In Card */}
          <div id="mf-signin" className="max-w-md mx-auto bg-white rounded-2xl border border-slate-200 shadow-xl p-6 sm:p-8 space-y-5">
            <div className="flex items-center space-x-3 border-b border-slate-100 pb-3">
              <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-sm">
                <Mic className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-lg font-black text-slate-900">MandiFlow OS Sign In</h2>
                <p className="text-xs text-slate-500">Enter your Security PIN to launch workspace</p>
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
      </section>

      <footer className="bg-white border-t border-slate-200 py-5 px-4 text-center text-xs text-slate-500">
        <span className="font-bold text-slate-800">MandiFlow OS</span> • Delhi NCR Lighting &amp; Electrical Wholesale Platform • Light B2B SaaS
      </footer>
    </div>
  );
};
