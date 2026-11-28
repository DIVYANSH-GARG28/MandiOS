import React, { useState, useEffect } from 'react';
import {
  Users, Search, ShieldCheck, CreditCard, Phone,
  Building, MapPin, AlertCircle, ArrowUpRight
} from 'lucide-react';
import { Customer } from '../types';
import { fetchCustomers } from '../services/api';

export const Customers: React.FC = () => {
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [searchTerm, setSearchTerm] = useState<string>('');

  useEffect(() => {
    fetchCustomers(searchTerm)
      .then(data => {
        setCustomers(data);
        setLoading(false);
      })
      .catch(err => {
        console.error(err);
        setLoading(false);
      });
  }, [searchTerm]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-black text-slate-900">Delhi NCR Customer Accounts</h1>
            <span className="text-xs font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-800">
              {customers.length} Verified Dealers
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Registered electrical retail stores, lighting contractors, and wholesale trade accounts
          </p>
        </div>

        {/* Search */}
        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search dealer name, city, phone..."
            className="w-full bg-slate-50 border border-slate-200 rounded-xl pl-9 pr-3 py-2 text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
      </div>

      {/* Customers Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {loading ? (
          <div className="col-span-3 text-center py-12 text-slate-400 text-xs">
            Loading dealer registry...
          </div>
        ) : customers.length === 0 ? (
          <div className="col-span-3 text-center py-12 text-slate-400 text-xs">
            No customers match the query.
          </div>
        ) : (
          customers.map(c => {
            const limit = Number(c.credit_limit);
            const outstanding = Number(c.outstanding_balance);
            const utilization = limit > 0 ? Math.min(100, Math.round((outstanding / limit) * 100)) : 0;
            const isNearLimit = utilization >= 80;

            return (
              <div
                key={c.id}
                className={`bg-white rounded-xl border p-5 shadow-sm space-y-3 transition-all hover:shadow-md ${
                  isNearLimit ? 'border-amber-300' : 'border-slate-200'
                }`}
              >
                <div className="flex justify-between items-start">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="text-xs font-mono font-bold text-slate-400">{c.code}</span>
                      <span className={`text-[10px] font-extrabold px-1.5 py-0.5 rounded ${
                        c.tier === 'A' ? 'bg-blue-100 text-blue-700' : 'bg-slate-100 text-slate-600'
                      }`}>
                        Tier {c.tier}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-slate-900 mt-1">{c.name}</h3>
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] text-slate-400 font-bold block uppercase">Terms</span>
                    <span className="text-xs font-semibold text-slate-700">{c.payment_terms.replace('_', ' ')}</span>
                  </div>
                </div>

                <div className="space-y-1 text-xs text-slate-500">
                  <div className="flex items-center space-x-2">
                    <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span>{c.city}, {c.state}</span>
                  </div>
                  <div className="flex items-center space-x-2">
                    <Phone className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span>{c.phone}</span>
                  </div>
                  {c.gstin && (
                    <div className="text-[10px] font-mono text-slate-400">
                      GSTIN: {c.gstin}
                    </div>
                  )}
                </div>

                {/* Credit Progress Bar */}
                <div className="pt-2 border-t border-slate-100 space-y-1.5 text-xs">
                  <div className="flex justify-between items-center text-[11px]">
                    <span className="text-slate-500">Outstanding: <strong>₹{outstanding.toLocaleString('en-IN')}</strong></span>
                    <span className="text-slate-400">Limit: ₹{limit.toLocaleString('en-IN')}</span>
                  </div>
                  <div className="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
                    <div
                      className={`h-full transition-all rounded-full ${
                        utilization >= 90 ? 'bg-red-500' : utilization >= 70 ? 'bg-amber-500' : 'bg-blue-600'
                      }`}
                      style={{ width: `${utilization}%` }}
                    />
                  </div>
                  <div className="flex justify-between text-[10px]">
                    <span className={isNearLimit ? 'text-amber-700 font-bold' : 'text-slate-400'}>
                      {utilization}% credit utilized
                    </span>
                    <span className="text-slate-400">
                      Avail: ₹{Math.max(0, limit - outstanding).toLocaleString('en-IN')}
                    </span>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
