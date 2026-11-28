import React from 'react';
import { X, Mic, CheckCircle2, ShieldCheck, HelpCircle, ArrowRight } from 'lucide-react';
import { Language, translations } from '../services/i18n';

interface WalkthroughModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentLang: Language;
}

export const WalkthroughModal: React.FC<WalkthroughModalProps> = ({
  isOpen,
  onClose,
  currentLang
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-lg w-full p-6 space-y-5 animate-in fade-in zoom-in-95 duration-200">
        <div className="flex justify-between items-start border-b border-slate-100 pb-3">
          <div className="flex items-center space-x-2">
            <div className="w-8 h-8 rounded-lg bg-blue-100 text-blue-700 flex items-center justify-center">
              <HelpCircle className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-black text-slate-900">MandiFlow OS — Kaam Kaise Karein?</h2>
              <p className="text-xs text-slate-500">1-Minute Guided Walkthrough for Operators</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="space-y-4 text-xs text-slate-700 leading-relaxed">
          {/* Step 1 */}
          <div className="flex items-start space-x-3 p-3 bg-slate-50 rounded-xl">
            <div className="w-6 h-6 rounded-full bg-blue-600 text-white font-bold flex items-center justify-center shrink-0 text-xs">
              1
            </div>
            <div>
              <span className="font-extrabold text-slate-900 block text-sm">Naya Order (Bolkar Banao)</span>
              <span>
                Home screen par <strong>Naya Order</strong> dabayein aur mic tap karein. Hindi ya Hinglish mein sidha bole:
                <em className="text-blue-700 block mt-1 font-semibold">
                  "Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se."
                </em>
              </span>
            </div>
          </div>

          {/* Step 2 */}
          <div className="flex items-start space-x-3 p-3 bg-slate-50 rounded-xl">
            <div className="w-6 h-6 rounded-full bg-blue-600 text-white font-bold flex items-center justify-center shrink-0 text-xs">
              2
            </div>
            <div>
              <span className="font-extrabold text-slate-900 block text-sm">Wispr Flow Ya Keyboard Typing</span>
              <span>
                Agar aapke phone ya computer mein <strong>Wispr Flow</strong> hai, toh Hinglish language select karke direct text field mein dictate karein. Ya keyboard se seedha type karein.
              </span>
            </div>
          </div>

          {/* Step 3 */}
          <div className="flex items-start space-x-3 p-3 bg-slate-50 rounded-xl">
            <div className="w-6 h-6 rounded-full bg-blue-600 text-white font-bold flex items-center justify-center shrink-0 text-xs">
              3
            </div>
            <div>
              <span className="font-extrabold text-slate-900 block text-sm">Automatic Stock & Credit Check</span>
              <span>
                System turant godown mein available stock (On-Hand − Reserved − Damaged − Blocked) aur customer ki udhaar limit check karta hai. Agar stock kam hai ya limit paar hai, toh aapko saaf shabdon mein sujhav deta hai.
              </span>
            </div>
          </div>

          {/* Step 4 */}
          <div className="flex items-start space-x-3 p-3 bg-slate-50 rounded-xl">
            <div className="w-6 h-6 rounded-full bg-blue-600 text-white font-bold flex items-center justify-center shrink-0 text-xs">
              4
            </div>
            <div>
              <span className="font-extrabold text-slate-900 block text-sm">Financial Suraksha (Confirm Button)</span>
              <span>
                Awaaz se transaction kabhi bina permission execute nahi hoti. Screen par <strong>Confirm Order</strong> button dabane par hi stock reserve hota hai aur Tally sync hota hai.
              </span>
            </div>
          </div>
        </div>

        <div className="pt-2 flex justify-end">
          <button
            onClick={onClose}
            className="w-full sm:w-auto px-6 py-2.5 bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs rounded-xl transition-all shadow-md"
          >
            Samajh Gaya / Start Order
          </button>
        </div>
      </div>
    </div>
  );
};
