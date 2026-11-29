import React, { useState } from 'react';
import { Lock, Mic, X, KeyRound } from 'lucide-react';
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

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6 space-y-5">
        <div className="flex items-start justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center">
              <Mic className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-lg font-black text-slate-900">MandiFlow OS Sign In</h2>
              <p className="text-xs text-slate-500">Authenticated Role Access</p>
            </div>
          </div>
          {canClose && onClose && (
            <button
              onClick={onClose}
              aria-label="Close login dialog"
              className="p-1 text-slate-400 hover:text-slate-600 rounded-lg"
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
                className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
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
                className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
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
                className="w-full bg-slate-50 border border-slate-200 rounded-xl pl-9 pr-3 py-2.5 text-sm font-mono font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-3 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white font-black text-sm rounded-xl flex items-center justify-center space-x-2 shadow-sm"
          >
            <Lock className="w-4 h-4" />
            <span>{submitting ? 'Authenticating...' : 'Authenticate & Continue'}</span>
          </button>
        </form>
      </div>
    </div>
  );
};
