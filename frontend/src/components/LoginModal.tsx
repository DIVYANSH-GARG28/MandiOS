import React, { useState } from 'react';
import { Lock, Mic, X, KeyRound, ShieldCheck, Boxes, FileSpreadsheet } from 'lucide-react';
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

  if (!isOpen) return null;

  const effectiveUsername = users.length > 0
    ? (users.some(u => u.username === selectedUsername) ? selectedUsername : users[0].username)
    : (selectedUsername.trim() || 'operator');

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

  const formCard = (
    <div className="space-y-5 w-full">
      <div className="flex items-start justify-between border-b border-slate-100 pb-4">
        <div className="flex items-center space-x-3">
          <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-md shadow-blue-600/20">
            <Mic className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-lg font-black text-slate-900 tracking-tight">MandiFlow OS Sign In</h2>
            <p className="text-xs text-slate-500 font-medium">Authenticated Role Access • Delhi NCR</p>
          </div>
        </div>
        {canClose && onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close login dialog"
            className="p-1.5 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg transition-colors"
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
    </div>
  );

  // Role-switch modal overlay when user is already signed in
  if (canClose) {
    return (
      <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-4">
        <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6">
          {formCard}
        </div>
      </div>
    );
  }

  // Full-page Jeevika-style clean light split-screen Login Page
  return (
    <div className="fixed inset-0 z-50 bg-mandi-canvas overflow-y-auto flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-5xl bg-white rounded-3xl border border-slate-200 shadow-xl overflow-hidden grid grid-cols-1 lg:grid-cols-12">
        {/* Left Project Showcase Column */}
        <div className="hidden lg:flex lg:col-span-7 flex-col justify-between p-8 bg-gradient-to-br from-blue-50/80 via-white to-slate-50 border-r border-slate-200">
          <div>
            <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-blue-100/80 text-blue-700 text-[11px] font-extrabold uppercase tracking-wider mb-4">
              <Mic className="w-3.5 h-3.5" />
              <span>MandiFlow OS • Wholesale Voice Platform</span>
            </div>
            <h1 className="text-2xl font-black text-slate-900 tracking-tight leading-snug">
              Speak Naturally. Execute Reliably.
            </h1>
            <p className="text-sm text-slate-600 mt-1.5 leading-relaxed">
              Convert Hinglish counter instructions, WhatsApp lists, and handwritten slips into verified sales orders with live godown stock &amp; Tally XML sync.
            </p>
          </div>

          <div className="my-6 rounded-2xl overflow-hidden border border-slate-200 bg-white shadow-sm">
            <img
              src="/images/login-hero.jpg"
              alt="MandiFlow OS electrical wholesale godown and voice workspace illustration"
              className="w-full h-56 object-cover object-center"
            />
          </div>

          <div className="grid grid-cols-3 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-white border border-slate-200/90 flex items-center space-x-2">
              <Mic className="w-4 h-4 text-blue-600 shrink-0" />
              <span className="font-bold text-slate-700">Hinglish &amp; Hindi</span>
            </div>
            <div className="p-3 rounded-xl bg-white border border-slate-200/90 flex items-center space-x-2">
              <Boxes className="w-4 h-4 text-emerald-600 shrink-0" />
              <span className="font-bold text-slate-700">Atomic Stock CAS</span>
            </div>
            <div className="p-3 rounded-xl bg-white border border-slate-200/90 flex items-center space-x-2">
              <FileSpreadsheet className="w-4 h-4 text-amber-600 shrink-0" />
              <span className="font-bold text-slate-700">Tally Prime XML</span>
            </div>
          </div>
        </div>

        {/* Right Sign-In Card Column */}
        <div className="lg:col-span-5 p-6 sm:p-10 flex flex-col justify-between bg-white">
          <div className="lg:hidden mb-4 rounded-xl overflow-hidden border border-slate-200">
            <img
              src="/images/login-hero.jpg"
              alt="MandiFlow OS wholesale workspace"
              className="w-full h-36 object-cover object-center"
            />
          </div>

          {formCard}

          <div className="mt-6 pt-4 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-400">
            <span className="flex items-center space-x-1 font-semibold text-slate-500">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span>Argon2id + Tenant Isolated</span>
            </span>
            <span className="font-mono">v1.0.0</span>
          </div>
        </div>
      </div>
    </div>
  );
};
