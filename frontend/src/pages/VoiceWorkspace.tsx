import React, { useState, useEffect, useRef } from 'react';
import {
  Mic, MicOff, Send, AlertCircle, CheckCircle2, RefreshCw,
  Building, User, Package, Hash, ShieldCheck, ShieldAlert,
  ArrowRight, Trash2, Edit3, Volume2, Sparkles, HelpCircle
} from 'lucide-react';
import {
  User as UserType, Warehouse, OrderDraft, ClarificationOption,
  StockValidationDetail, CreditValidationDetail, VoiceProcessResponse, Order
} from '../types';
import { processVoiceInput, applyClarification, createOrder } from '../services/api';
import { speechManager } from '../services/speech';

interface VoiceWorkspaceProps {
  currentUser: UserType;
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
  onOrderCreated: (order: Order) => void;
  onNavigateToOrders: () => void;
  onNavigateToApprovals: () => void;
  initialProductQuery?: string;
}

export const VoiceWorkspace: React.FC<VoiceWorkspaceProps> = ({
  currentUser,
  warehouses: _warehouses,
  selectedWarehouse,
  onOrderCreated,
  onNavigateToOrders,
  onNavigateToApprovals,
  initialProductQuery
}) => {
  // Voice states
  const [isListening, setIsListening] = useState<boolean>(false);
  const [voiceStep, setVoiceStep] = useState<VoiceProcessResponse['step']>('IDLE');
  const [transcript, setTranscript] = useState<string>('');
  const [typedInput, setTypedInput] = useState<string>('');
  const [speechFeedback, setSpeechFeedback] = useState<string>('Namaste! Kiska order banana hai?');
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [wisprFlowMode, setWisprFlowMode] = useState<boolean>(false);

  const commandInputRef = useRef<HTMLInputElement>(null);

  // Transaction draft and validation
  const [draft, setDraft] = useState<OrderDraft>({
    customer_id: undefined,
    customer_name: undefined,
    warehouse_id: selectedWarehouse?.id,
    warehouse_name: selectedWarehouse?.name,
    warehouse_code: selectedWarehouse?.code,
    items: [],
    subtotal: 0,
    gst_amount: 0,
    total_amount: 0,
    status: 'DRAFT',
  });

  const [clarifications, setClarifications] = useState<ClarificationOption[]>([]);
  const [stockValidation, setStockValidation] = useState<StockValidationDetail | null>(null);
  const [creditValidation, setCreditValidation] = useState<CreditValidationDetail | null>(null);
  const [validationPassed, setValidationPassed] = useState<boolean>(false);
  const [requiresApproval, setRequiresApproval] = useState<boolean>(false);
  const [canConfirm, setCanConfirm] = useState<boolean>(false);
  const [isCommitting, setIsCommitting] = useState<boolean>(false);
  const [completedOrder, setCompletedOrder] = useState<Order | null>(null);

  // Conversation history log
  const [history, setHistory] = useState<Array<{ sender: 'user' | 'system'; text: string; time: string }>>([
    { sender: 'system', text: 'Namaste! Apna order boliye.', time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
  ]);

  const historyEndRef = useRef<HTMLDivElement>(null);

  // Setup Web Speech API callbacks
  useEffect(() => {
    speechManager.setCallbacks(
      (text: string, isFinal: boolean) => {
        setTranscript(text);
        if (isFinal) {
          handleExecuteInstruction(text);
        }
      },
      (error: string) => {
        setVoiceError(error);
        setIsListening(false);
      },
      (listening: boolean) => {
        setIsListening(listening);
        if (listening) {
          setVoiceStep('LISTENING');
        } else if (voiceStep === 'LISTENING') {
          setVoiceStep('TRANSCRIBING');
        }
      }
    );

    return () => {
      speechManager.stopListening();
      speechManager.cancelSpeaking();
    };
  }, [draft, voiceStep]);

  useEffect(() => {
    if (initialProductQuery) {
      setTypedInput(initialProductQuery);
      handleExecuteInstruction(initialProductQuery);
    }
  }, [initialProductQuery]);

  useEffect(() => {
    if (wisprFlowMode && commandInputRef.current) {
      commandInputRef.current.focus();
    }
  }, [wisprFlowMode]);

  // Sync warehouse from header if draft has none
  useEffect(() => {
    if (selectedWarehouse && !draft.warehouse_id) {
      setDraft(prev => ({
        ...prev,
        warehouse_id: selectedWarehouse.id,
        warehouse_name: selectedWarehouse.name,
        warehouse_code: selectedWarehouse.code,
      }));
    }
  }, [selectedWarehouse]);

  // Voice toggle button handler
  const handleToggleMic = () => {
    setVoiceError(null);
    if (!isListening) {
      // Prompt greeting when starting from idle
      if (voiceStep === 'IDLE') {
        speechManager.speak('Namaste! Apna order boliye.');
      }
      speechManager.startListening();
    } else {
      speechManager.stopListening();
      if (transcript.trim()) {
        handleExecuteInstruction(transcript);
      }
    }
  };

  // Main instruction processor (voice or typed)
  const handleExecuteInstruction = async (textToProcess: string) => {
    if (!textToProcess.trim()) return;

    speechManager.stopListening();
    setVoiceStep('PARSING');
    setVoiceError(null);

    // Add user message to history
    const userTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    setHistory(prev => [...prev, { sender: 'user', text: textToProcess, time: userTime }]);

    try {
      const response = await processVoiceInput(
        textToProcess,
        draft,
        selectedWarehouse?.id,
        currentUser.id
      );

      // Update state with response
      setVoiceStep(response.step);
      setSpeechFeedback(response.speech_response);
      setDraft(response.draft);
      setClarifications(response.clarifications || []);
      setStockValidation(response.stock_validation || null);
      setCreditValidation(response.credit_validation || null);
      setValidationPassed(response.validation_passed);
      setRequiresApproval(response.requires_approval);
      setCanConfirm(response.can_confirm);

      // Add system response to history
      const sysTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      setHistory(prev => [...prev, { sender: 'system', text: response.speech_response, time: sysTime }]);

      // Speak feedback out loud
      speechManager.speak(response.speech_response);

      // Clear input fields
      setTranscript('');
      setTypedInput('');
    } catch (err: any) {
      setVoiceStep('FAILED');
      const errMsg = err.message || 'Processing failed';
      setVoiceError(errMsg);
      setSpeechFeedback('Awaaz process karne mein dikkat aayi. Kripya dobara boliye.');
      speechManager.speak('Awaaz process karne mein dikkat aayi. Kripya dobara boliye.');
    }
  };

  // Handle clarification selection
  const handleSelectClarification = async (option: ClarificationOption) => {
    try {
      setVoiceStep('RESOLVING');
      const response = await applyClarification(
        option.field,
        option.value,
        draft,
        currentUser.id
      );

      setVoiceStep(response.step);
      setSpeechFeedback(response.speech_response);
      setDraft(response.draft);
      setClarifications(response.clarifications || []);
      setStockValidation(response.stock_validation || null);
      setCreditValidation(response.credit_validation || null);
      setValidationPassed(response.validation_passed);
      setRequiresApproval(response.requires_approval);
      setCanConfirm(response.can_confirm);

      const sysTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      setHistory(prev => [
        ...prev,
        { sender: 'user', text: `Selected: ${option.label}`, time: sysTime },
        { sender: 'system', text: response.speech_response, time: sysTime }
      ]);

      speechManager.speak(response.speech_response);
    } catch (err: any) {
      setVoiceError(err.message || 'Failed to apply clarification');
    }
  };

  // Physical Confirm Order Execution
  // "Speech alone must never execute financial transactions. Require a separate Confirm Order button."
  const handlePhysicalConfirmOrder = async () => {
    if (!draft.customer_id || !draft.warehouse_id || draft.items.length === 0) {
      setVoiceError('Invalid order draft. Missing customer, warehouse, or items.');
      return;
    }

    setIsCommitting(true);
    setVoiceStep('COMMITTING');

    try {
      const orderPayload = {
        customer_id: draft.customer_id,
        warehouse_id: draft.warehouse_id,
        items: draft.items.map(it => ({
          product_id: it.product_id,
          quantity: it.quantity,
          pack_units: it.pack_units,
          cartons: it.cartons,
          unit_price: it.unit_price,
          total_price: it.total_price,
          gst_amount: it.gst_amount,
          notes: it.notes
        })),
        voice_transcript: history.map(h => `${h.sender}: ${h.text}`).join(' | '),
        idempotency_key: `VOICE-${Date.now()}-${draft.customer_id}`
      };

      const created = await createOrder(orderPayload, currentUser.id);
      setIsCommitting(false);
      setCompletedOrder(created);
      onOrderCreated(created);

      const successMsg = created.approval_required
        ? `Order ${created.order_number} credit limit breach ke kaaran owner approval ke liye bhej diya gaya hai.`
        : `Order successfully create ho gaya. Order number ${created.order_number}.`;

      setSpeechFeedback(successMsg);
      speechManager.speak(successMsg);
      setVoiceStep('COMPLETED');

      // Add to conversation history
      const sysTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      setHistory(prev => [...prev, { sender: 'system', text: successMsg, time: sysTime }]);
    } catch (err: any) {
      setIsCommitting(false);
      setVoiceStep('FAILED');
      const errMsg = err.message || 'Failed to create sales order';
      setVoiceError(errMsg);
      speechManager.speak('Order execution fail ho gaya. Error check karein.');
    }
  };

  // Reset Draft to start over
  const handleResetDraft = () => {
    setDraft({
      customer_id: undefined,
      customer_name: undefined,
      warehouse_id: selectedWarehouse?.id,
      warehouse_name: selectedWarehouse?.name,
      warehouse_code: selectedWarehouse?.code,
      items: [],
      subtotal: 0,
      gst_amount: 0,
      total_amount: 0,
      status: 'DRAFT',
    });
    setClarifications([]);
    setStockValidation(null);
    setCreditValidation(null);
    setValidationPassed(false);
    setRequiresApproval(false);
    setCanConfirm(false);
    setCompletedOrder(null);
    setVoiceStep('IDLE');
    setSpeechFeedback('Namaste! Apna order boliye.');
    speechManager.speak('Draft reset ho gaya. Naya order boliye.');
  };

  // Preset quick speech prompts to demo all prompt edge cases
  const demoPresets = [
    {
      title: 'Mandatory Demo Flow',
      text: 'Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se.',
      tag: 'Happy Path'
    },
    {
      title: 'Clarification Needed',
      text: 'Sharma Traders ke liye 50 Philips 18 watt panels ka order banao',
      tag: 'WW vs CW'
    },
    {
      title: 'Quantity Correction',
      text: '50 nahi, 15 pieces',
      tag: 'Correction'
    },
    {
      title: 'Insufficient Stock',
      text: 'Sharma Traders ke liye 40 Havells 36 watt batten ka order banao, Bawana godown se.',
      tag: '25 Available'
    },
    {
      title: 'Credit Limit Breach',
      text: 'Sharma Electricals ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se.',
      tag: 'Approval Req'
    },
    {
      title: 'Stock Enquiry',
      text: 'Bawana mein Philips 18W ka stock kitna hai?',
      tag: 'Stock Check'
    },
    {
      title: 'Balance Enquiry',
      text: 'Sharma Electricals ka udhaar kitna hai?',
      tag: 'Balance Check'
    },
  ];

  return (
    <div className="space-y-6">
      {/* Top Voice Header with State Indicator */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <span className="text-xs font-bold uppercase tracking-wider text-blue-600">Voice Workspace Terminal</span>
            <span className="text-slate-300">•</span>
            {/* Step Badges */}
            <span className={`text-xs font-extrabold px-2.5 py-0.5 rounded-full ${
              voiceStep === 'COMPLETED' ? 'bg-emerald-100 text-emerald-800' :
              voiceStep === 'FAILED' ? 'bg-red-100 text-red-800' :
              voiceStep === 'APPROVAL_REQUIRED' ? 'bg-amber-100 text-amber-800' :
              voiceStep === 'CLARIFICATION' ? 'bg-purple-100 text-purple-800' :
              voiceStep === 'LISTENING' ? 'bg-blue-600 text-white animate-pulse' :
              'bg-slate-100 text-slate-700'
            }`}>
              STATUS: {voiceStep}
            </span>
          </div>
          <h1 className="text-xl font-black text-slate-900 mt-1">Delhi NCR Counter Sales Execution</h1>
        </div>

        {/* TTS Speech Response Bubble */}
        <div className="flex items-center space-x-3 bg-blue-50/80 border border-blue-200 rounded-xl px-4 py-2.5 text-xs text-blue-900 max-w-xl">
          <Volume2 className="w-5 h-5 text-blue-600 shrink-0" />
          <span className="font-semibold">{speechFeedback}</span>
        </div>
      </div>

      {/* Main Grid: Left Control Panel & Right Order Draft Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Voice Control & Live Transcript (7 cols) */}
        <div className="lg:col-span-7 space-y-6">
          {/* Main Voice Hub Card */}
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col items-center text-center relative overflow-hidden">
            {/* Listening Wave Animation */}
            {isListening && (
              <div className="flex items-center space-x-1.5 mb-3 h-8">
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-1"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-2"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-3"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-4"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-5"></span>
              </div>
            )}

            {/* Giant Microphone Button */}
            <button
              onClick={handleToggleMic}
              className={`w-24 h-24 rounded-full flex items-center justify-center transition-all shadow-xl ${
                isListening
                  ? 'bg-red-500 text-white shadow-red-500/30 scale-105 animate-pulse'
                  : 'bg-blue-600 text-white shadow-blue-500/25 hover:bg-blue-700 hover:scale-105 active:scale-95'
              }`}
            >
              {isListening ? <MicOff className="w-10 h-10" /> : <Mic className="w-10 h-10" />}
            </button>

            <span className="mt-3 text-sm font-bold text-slate-800">
              {isListening ? 'Suniye... Bolna band karne par tap karein' : 'Tap to Speak (Hindi / Hinglish / English)'}
            </span>
            <p className="text-xs text-slate-500 max-w-md mt-1">
              "Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se."
            </p>

            {voiceError && (
              <div className="mt-3 p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 flex items-center space-x-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-red-500" />
                <span>{voiceError}</span>
              </div>
            )}

            {/* Live Interim Transcript */}
            {transcript && (
              <div className="mt-4 w-full bg-slate-50 border border-slate-200 rounded-xl p-3 text-left">
                <div className="text-[11px] font-bold text-slate-400 uppercase">Live Speech Capture</div>
                <div className="text-sm font-semibold text-slate-900 mt-0.5">{transcript}</div>
              </div>
            )}

            {/* Wispr Flow Mode Banner & Keyboard Input */}
            <div className="mt-5 w-full space-y-2">
              <div className="flex items-center justify-between text-xs">
                <button
                  type="button"
                  onClick={() => {
                    const next = !wisprFlowMode;
                    setWisprFlowMode(next);
                    if (next && commandInputRef.current) commandInputRef.current.focus();
                  }}
                  className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg font-bold text-xs transition-all ${
                    wisprFlowMode
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                  }`}
                >
                  <span>⚡ Wispr Flow Dictation Mode</span>
                  <span className={`text-[10px] px-1.5 py-0.2 rounded ${wisprFlowMode ? 'bg-blue-700 text-white' : 'bg-slate-200'}`}>
                    {wisprFlowMode ? 'ACTIVE (FOCUSED)' : 'ENABLE'}
                  </span>
                </button>

                <span className="text-[11px] text-slate-400 hidden sm:inline">
                  3 Input Methods: Mic • Wispr Flow • Typing
                </span>
              </div>

              {wisprFlowMode && (
                <div className="p-2.5 bg-blue-50/70 border border-blue-200 rounded-xl text-left text-[11px] text-blue-900 leading-snug">
                  <strong>💡 Wispr Flow Setup Guide:</strong> Apne Wispr Flow app mein <strong>Hinglish</strong> language select karein. Is field mein focus karke hotkey dabayein ya bolte rahein — transcript sidha command line mein aayegi.
                </div>
              )}

              <div className="flex items-center space-x-2">
                <div className="relative flex-1">
                  <input
                    ref={commandInputRef}
                    type="text"
                    value={typedInput}
                    onChange={(e) => setTypedInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleExecuteInstruction(typedInput);
                    }}
                    placeholder={wisprFlowMode ? "Dictate via Wispr Flow or type Hinglish..." : "Hinglish mein type karein (e.g. 50 nahi, 15 pieces)..."}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-all shadow-inner"
                  />
                  {typedInput && (
                    <button
                      onClick={() => setTypedInput('')}
                      className="absolute right-3 top-3.5 text-slate-400 hover:text-slate-600 font-bold"
                    >
                      ×
                    </button>
                  )}
                </div>
                <button
                  onClick={() => handleExecuteInstruction(typedInput)}
                  disabled={!typedInput.trim()}
                  className="bg-blue-600 disabled:bg-slate-200 disabled:text-slate-400 text-white px-5 py-3 rounded-xl font-bold text-sm hover:bg-blue-700 transition-all flex items-center space-x-1 shadow-sm shrink-0 min-h-[48px]"
                >
                  <Send className="w-4 h-4" />
                  <span>Send</span>
                </button>
              </div>
            </div>
          </div>

          {/* Quick Demo Voice Presets */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-bold text-slate-700 uppercase tracking-wider flex items-center space-x-1">
                <Sparkles className="w-3.5 h-3.5 text-blue-600" />
                <span>One-Click Voice Test Scenarios</span>
              </span>
              <span className="text-[11px] text-slate-400">Click to execute scenario</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {demoPresets.map((preset, idx) => (
                <button
                  key={idx}
                  onClick={() => handleExecuteInstruction(preset.text)}
                  className="text-left text-xs bg-slate-50 hover:bg-blue-50 hover:border-blue-200 border border-slate-200 rounded-lg p-2 transition-all flex items-center space-x-2 group"
                >
                  <span className="font-bold text-slate-800 group-hover:text-blue-700">{preset.title}:</span>
                  <span className="text-slate-500 font-mono text-[11px] truncate max-w-[200px]">{preset.text}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-100 text-blue-700 shrink-0">
                    {preset.tag}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Clarification Cards (if ambiguous product or customer) */}
          {clarifications.length > 0 && (
            <div className="bg-purple-50/70 border border-purple-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center space-x-2 text-purple-900 font-bold text-sm mb-2">
                <HelpCircle className="w-4 h-4 text-purple-600" />
                <span>Clarification Required (Ambiguity Detected)</span>
              </div>
              <p className="text-xs text-purple-800 mb-3">
                System ko exact SKU ya Customer confirm karne ke liye option chunein:
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {clarifications.map((opt, idx) => (
                  <button
                    key={idx}
                    onClick={() => handleSelectClarification(opt)}
                    className="p-3 bg-white border border-purple-200 hover:border-purple-500 rounded-xl text-left transition-all shadow-sm hover:scale-[1.01]"
                  >
                    <div className="font-bold text-slate-900 text-sm">{opt.label}</div>
                    {opt.detail && <div className="text-xs text-slate-500 mt-0.5 font-mono">{opt.detail}</div>}
                    <div className="mt-2 flex items-center text-xs font-bold text-purple-600">
                      <span>Select this {opt.field}</span>
                      <ArrowRight className="w-3 h-3 ml-1" />
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Conversation History Drawer */}
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm max-h-60 overflow-y-auto">
            <div className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-2">
              Voice Session Transcript Log
            </div>
            <div className="space-y-2 text-xs">
              {history.map((h, i) => (
                <div
                  key={i}
                  className={`p-2.5 rounded-lg ${
                    h.sender === 'user' ? 'bg-blue-50 text-blue-900 ml-6' : 'bg-slate-50 text-slate-800 mr-6'
                  }`}
                >
                  <div className="flex justify-between font-bold text-[10px] text-slate-400 mb-0.5">
                    <span>{h.sender === 'user' ? 'OPERATOR' : 'MANDIFLOW OS'}</span>
                    <span>{h.time}</span>
                  </div>
                  <div>{h.text}</div>
                </div>
              ))}
              <div ref={historyEndRef} />
            </div>
          </div>
        </div>

        {/* Right Column: Order Draft Preview, Live Validations, & Confirm (5 cols) */}
        <div className="lg:col-span-5 space-y-6">
          {/* Order Draft Card */}
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <span className="text-xs font-semibold text-slate-400 uppercase">Live Sales Draft</span>
                <h2 className="text-base font-black text-slate-900">Transaction Summary</h2>
              </div>
              <button
                onClick={handleResetDraft}
                className="text-xs text-red-600 hover:text-red-700 font-bold flex items-center space-x-1"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            </div>

            {/* Extracted Entity Badges */}
            <div className="space-y-2 text-xs">
              {/* Customer */}
              <div className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50">
                <div className="flex items-center space-x-2 text-slate-600">
                  <User className="w-4 h-4 text-slate-400" />
                  <span className="font-semibold">Customer:</span>
                </div>
                <span className="font-bold text-slate-900">
                  {draft.customer_name || <span className="text-slate-400 font-normal">Pending identification</span>}
                </span>
              </div>

              {/* Godown */}
              <div className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50">
                <div className="flex items-center space-x-2 text-slate-600">
                  <Building className="w-4 h-4 text-slate-400" />
                  <span className="font-semibold">Godown:</span>
                </div>
                <span className="font-bold text-slate-900">
                  {draft.warehouse_name || 'Bawana Godown'}
                </span>
              </div>

              {/* Items List */}
              <div className="pt-2">
                <div className="text-[11px] font-bold text-slate-400 uppercase mb-2">Order Items</div>
                {draft.items.length > 0 ? (
                  draft.items.map((it, idx) => (
                    <div key={idx} className="p-3 border border-slate-200 rounded-xl space-y-1.5 mb-2 bg-slate-50/50">
                      <div className="flex justify-between items-start">
                        <div>
                          <div className="font-bold text-slate-900 text-sm">
                            {it.brand} {it.wattage}W ({it.color_cct})
                          </div>
                          <div className="text-xs text-slate-500 font-mono">{it.sku}</div>
                        </div>
                        <div className="text-right">
                          <span className="font-extrabold text-sm text-slate-900">₹{it.total_price.toLocaleString('en-IN')}</span>
                          <div className="text-[10px] text-slate-400">@ ₹{it.unit_price}/pc</div>
                        </div>
                      </div>
                      <div className="flex items-center justify-between text-xs pt-1 border-t border-slate-100 text-slate-600">
                        <span>Quantity: <strong>{it.quantity} {it.pack_units}</strong></span>
                        {it.notes && <span className="text-slate-400 italic text-[11px]">{it.notes}</span>}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="p-4 text-center border border-dashed border-slate-200 rounded-xl text-slate-400 text-xs">
                    Koi item draft nahi hua. Mic tap karke bole: "50 Philips 18 watt cool white panels..."
                  </div>
                )}
              </div>
            </div>

            {/* Financial Summary */}
            <div className="bg-slate-50 rounded-xl p-4 space-y-2 text-xs border border-slate-200">
              <div className="flex justify-between text-slate-600">
                <span>Subtotal</span>
                <span>₹{draft.subtotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>GST (18% Intrastate CGST+SGST)</span>
                <span>₹{draft.gst_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-sm font-black text-slate-900 pt-2 border-t border-slate-200">
                <span>Total Amount (INR)</span>
                <span>₹{draft.total_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
            </div>

            {/* Validation Feedback Indicators */}
            {/* 1. Stock Status */}
            {stockValidation && (
              <div className={`p-3 rounded-xl border text-xs ${
                stockValidation.is_sufficient ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : 'bg-amber-50 border-amber-200 text-amber-800'
              }`}>
                <div className="flex items-center space-x-2 font-bold mb-1">
                  {stockValidation.is_sufficient ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : <AlertCircle className="w-4 h-4 text-amber-600" />}
                  <span>Inventory Stock Validation</span>
                </div>
                <div className="text-[11px] space-y-0.5">
                  <div>Requested: {stockValidation.requested_qty} pcs | Available: <strong>{stockValidation.available_stock} pcs</strong></div>
                  <div className="text-slate-500 text-[10px]">Formula: On-Hand ({stockValidation.on_hand}) − Reserved ({stockValidation.reserved}) − Damaged ({stockValidation.damaged}) − Blocked ({stockValidation.blocked})</div>
                  {stockValidation.alternative_warehouses.length > 0 && (
                    <div className="mt-1 pt-1 border-t border-amber-200 font-semibold text-amber-900">
                      Other Godowns: {stockValidation.alternative_warehouses.map(a => `${a.warehouse_name} (${a.available_stock} pcs)`).join(', ')}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* 2. Credit Status */}
            {creditValidation && (
              <div className={`p-3 rounded-xl border text-xs ${
                creditValidation.is_breached ? 'bg-amber-50 border-amber-300 text-amber-900' : 'bg-emerald-50 border-emerald-200 text-emerald-800'
              }`}>
                <div className="flex items-center space-x-2 font-bold mb-1">
                  {creditValidation.is_breached ? <ShieldAlert className="w-4 h-4 text-amber-600" /> : <ShieldCheck className="w-4 h-4 text-emerald-600" />}
                  <span>Credit Limit Check</span>
                </div>
                <div className="text-[11px] space-y-0.5">
                  <div>Credit Limit: ₹{creditValidation.credit_limit.toLocaleString('en-IN')} | Outstanding: ₹{creditValidation.outstanding_balance.toLocaleString('en-IN')}</div>
                  <div>Projected: ₹{creditValidation.projected_balance.toLocaleString('en-IN')}</div>
                  {creditValidation.is_breached && (
                    <div className="text-red-700 font-bold mt-1">
                      ⚠️ Breach Amount: ₹{creditValidation.breach_amount.toLocaleString('en-IN')}. Requires Owner Approval!
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* SEPARATE PHYSICAL CONFIRM BUTTON */}
            {/* SPEECH ALONE MUST NEVER EXECUTE FINANCIAL TRANSACTIONS */}
            <div className="pt-2">
              <button
                onClick={handlePhysicalConfirmOrder}
                disabled={!canConfirm || isCommitting || draft.items.length === 0}
                className={`w-full py-3.5 px-4 rounded-xl font-black text-sm flex items-center justify-center space-x-2 transition-all shadow-md ${
                  requiresApproval
                    ? 'bg-amber-500 hover:bg-amber-600 text-white shadow-amber-500/20'
                    : canConfirm
                    ? 'bg-blue-600 hover:bg-blue-700 text-white shadow-blue-500/25 hover:scale-[1.01] active:scale-[0.99]'
                    : 'bg-slate-200 text-slate-400 cursor-not-allowed'
                }`}
              >
                {isCommitting ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    <span>Executing & Reserving Stock...</span>
                  </>
                ) : requiresApproval ? (
                  <>
                    <ShieldAlert className="w-4 h-4" />
                    <span>Submit for Owner Credit Approval</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Confirm Order (Execute Transaction)</span>
                  </>
                )}
              </button>
              <p className="text-[10px] text-center text-slate-400 mt-2">
                Speech alone never executes financial transactions. Physical confirmation required.
              </p>
            </div>
          </div>

          {/* Completed Order Banner */}
          {completedOrder && (
            <div className="bg-emerald-50 border-2 border-emerald-500 rounded-2xl p-5 shadow-lg space-y-3">
              <div className="flex items-center space-x-3">
                <div className="w-10 h-10 rounded-full bg-emerald-500 text-white flex items-center justify-center font-bold">
                  ✓
                </div>
                <div>
                  <h3 className="font-black text-emerald-900 text-base">Order Successfully Created!</h3>
                  <p className="text-xs text-emerald-700 font-mono font-bold">{completedOrder.order_number}</p>
                </div>
              </div>
              <div className="text-xs text-emerald-800 space-y-1 bg-white p-3 rounded-xl border border-emerald-200">
                <div className="flex justify-between">
                  <span>Status:</span>
                  <span className="font-bold">{completedOrder.status}</span>
                </div>
                <div className="flex justify-between">
                  <span>Tally Sync Simulation:</span>
                  <span className="font-bold text-blue-600">QUEUED / PENDING</span>
                </div>
                <div className="flex justify-between">
                  <span>Stock Reservation:</span>
                  <span className="font-bold text-emerald-600">ATOMICALLY RESERVED</span>
                </div>
              </div>
              <div className="flex space-x-2 pt-1">
                <button
                  onClick={onNavigateToOrders}
                  className="flex-1 bg-emerald-600 text-white font-bold text-xs py-2.5 rounded-lg hover:bg-emerald-700 transition-colors"
                >
                  View in Orders List
                </button>
                {completedOrder.approval_required && (
                  <button
                    onClick={onNavigateToApprovals}
                    className="flex-1 bg-amber-600 text-white font-bold text-xs py-2.5 rounded-lg hover:bg-amber-700 transition-colors"
                  >
                    Open Owner Approvals
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
