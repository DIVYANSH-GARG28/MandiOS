import React, { useState } from 'react';
import {
  Building2, Users, KeyRound, Mic, Volume2,
  Server, Shield, Info, CheckCircle2, Play
} from 'lucide-react';
import { Warehouse, User } from '../types';
import { speechManager } from '../services/speech';

interface SettingsProps {
  warehouses: Warehouse[];
  users: User[];
  currentUser: User;
  onUserChange: (user: User) => void;
}

export const Settings: React.FC<SettingsProps> = ({
  warehouses,
  users,
  currentUser,
  onUserChange
}) => {
  const [testSpeechStatus, setTestSpeechStatus] = useState<string | null>(null);

  const handleTestTTS = () => {
    setTestSpeechStatus('Speaking...');
    speechManager.speak('Namaste! MandiFlow OS voice system bilkul taiyar hai.', () => {
      setTestSpeechStatus('TTS Test Complete');
      setTimeout(() => setTestSpeechStatus(null), 3000);
    });
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <h1 className="text-xl font-black text-slate-900">System Configuration & Master Settings</h1>
        <p className="text-xs text-slate-500 mt-1">
          Multi-godown operations, authenticated role-based demo profiles, and voice engine diagnostics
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

        {/* Demo User Roles & Authentications */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex items-center space-x-2 border-b border-slate-100 pb-3">
            <Users className="w-5 h-5 text-blue-600" />
            <h2 className="text-sm font-bold text-slate-900">Demo User Accounts & Credentials</h2>
          </div>

          <div className="space-y-3">
            {users.map(u => {
              const isCurrent = u.id === currentUser.id;
              const pinDisplay = u.role === 'owner' ? '9999' : (u.role === 'accountant' ? '5678' : '1234');

              return (
                <div
                  key={u.id}
                  className={`p-3 rounded-xl border text-xs flex justify-between items-center transition-all ${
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
                      Username: {u.username} • Auth PIN: <strong className="text-slate-900">{pinDisplay}</strong>
                    </div>
                  </div>

                  <button
                    onClick={() => onUserChange(u)}
                    disabled={isCurrent}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
                      isCurrent
                        ? 'bg-blue-600 text-white cursor-default'
                        : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    {isCurrent ? 'Active Role' : 'Switch To'}
                  </button>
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
              <span className="font-bold text-emerald-600 flex items-center">
                <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                Browser Active
              </span>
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
    </div>
  );
};
