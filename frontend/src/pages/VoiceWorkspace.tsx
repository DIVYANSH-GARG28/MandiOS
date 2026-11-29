import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Mic, MicOff, Send, AlertCircle, CheckCircle2, RefreshCw,
  Building, User, ShieldCheck, ShieldAlert, ArrowRight, Trash2,
  Volume2, Sparkles, HelpCircle, WifiOff, Edit3
} from 'lucide-react';
import {
  User as UserType, Warehouse, OrderDraft, ClarificationOption,
  StockValidationDetail, CreditValidationDetail, VoiceProcessResponse, Order
} from '../types';
import {
  processVoiceInput,
  applyClarification,
  createOrder,
  fetchCurrentDraft,
  patchDraftItem,
  deleteDraftItem,
  cancelServerDraft,
  fetchCustomerHistory,
  CustomerHistoryResponse,
  transcribeAudioBlob,
  submitWhatsAppIntake,
  submitSlipOcrIntake,
  verifyDraftItemQuantity,
} from '../services/api';
import { speechManager } from '../services/speech';

interface VoiceWorkspaceProps {
  currentUser: UserType;
  warehouses: Warehouse[];
  selectedWarehouse: Warehouse | null;
  onOrderCreated: (order: Order) => void;
  onNavigateToOrders: () => void;
  onNavigateToApprovals: () => void;
  initialProductQuery?: string;
  onConsumeInitialQuery?: () => void;
}

const DRAFT_STORAGE_KEY = 'mandiflow_recoverable_draft_v1';

const PIPELINE_STEPS = [
  'IDLE', 'LISTENING', 'TRANSCRIBING', 'PARSING', 'RESOLVING',
  'VALIDATING', 'CLARIFICATION', 'REVIEW', 'COMMITTING', 'COMPLETED'
] as const;

function buildEmptyDraft(wh: Warehouse | null): OrderDraft {
  return {
    customer_id: undefined,
    customer_name: undefined,
    warehouse_id: wh?.id,
    warehouse_name: wh?.name,
    warehouse_code: wh?.code,
    items: [],
    subtotal: 0,
    gst_amount: 0,
    total_amount: 0,
    status: 'DRAFT',
  };
}

function loadSavedDraft(wh: Warehouse | null): OrderDraft {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as OrderDraft;
      if (parsed && (parsed.customer_id || (parsed.items && parsed.items.length > 0))) {
        return parsed;
      }
    }
  } catch {
    // ignore storage errors
  }
  return buildEmptyDraft(wh);
}

export const VoiceWorkspace: React.FC<VoiceWorkspaceProps> = ({
  currentUser,
  warehouses: _warehouses,
  selectedWarehouse,
  onOrderCreated,
  onNavigateToOrders,
  onNavigateToApprovals,
  initialProductQuery,
  onConsumeInitialQuery,
}) => {
  const [isListening, setIsListening] = useState<boolean>(false);
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false);
  const [isRecordingAudio, setIsRecordingAudio] = useState<boolean>(false);
  const [isOnline, setIsOnline] = useState<boolean>(typeof navigator !== 'undefined' ? navigator.onLine : true);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const [voiceStep, setVoiceStep] = useState<VoiceProcessResponse['step']>('IDLE');
  const [editableTranscript, setEditableTranscript] = useState<string>('');
  const [typedInput, setTypedInput] = useState<string>('');
  const [speechFeedback, setSpeechFeedback] = useState<string>('Namaste! Apna order boliye.');
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [wisprFlowMode, setWisprFlowMode] = useState<boolean>(false);

  const commandInputRef = useRef<HTMLInputElement>(null);

  const [draft, setDraft] = useState<OrderDraft>(() => loadSavedDraft(selectedWarehouse));
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => `VOICE-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);

  const [clarifications, setClarifications] = useState<ClarificationOption[]>([]);
  const [stockValidation, setStockValidation] = useState<StockValidationDetail | null>(null);
  const [creditValidation, setCreditValidation] = useState<CreditValidationDetail | null>(null);
  const [requiresApproval, setRequiresApproval] = useState<boolean>(false);
  const [riskTier, setRiskTier] = useState<string>('LOW_RISK_ROUTINE');
  const [riskReasons, setRiskReasons] = useState<string[]>([]);
  const [canConfirm, setCanConfirm] = useState<boolean>(false);
  const [isCommitting, setIsCommitting] = useState<boolean>(false);
  const [completedOrder, setCompletedOrder] = useState<Order | null>(null);
  const [customerHistory, setCustomerHistory] = useState<CustomerHistoryResponse | null>(null);
  const [showWhatsAppPaste, setShowWhatsAppPaste] = useState<boolean>(false);
  const [whatsAppText, setWhatsAppText] = useState<string>('');
  const [ocrUncertainFields, setOcrUncertainFields] = useState<Array<{ line?: number; text?: string; reason: string; detail?: string }>>([]);
  const [speechNumericWarnings, setSpeechNumericWarnings] = useState<string[]>([]);

  const [history, setHistory] = useState<Array<{ sender: 'user' | 'system'; text: string; time: string }>>(() => [
    { sender: 'system', text: 'Namaste! Apna order boliye.', time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
  ]);

  const draftRef = useRef<OrderDraft>(draft);
  const selectedWarehouseRef = useRef<Warehouse | null>(selectedWarehouse);
  const currentUserRef = useRef<UserType>(currentUser);
  const voiceStepRef = useRef<VoiceProcessResponse['step']>(voiceStep);

  useEffect(() => {
    draftRef.current = draft;
    try {
      if (draft.customer_id || draft.items.length > 0) {
        localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft));
      } else {
        localStorage.removeItem(DRAFT_STORAGE_KEY);
      }
    } catch {
      // ignore storage errors
    }
  }, [draft]);

  useEffect(() => {
    selectedWarehouseRef.current = selectedWarehouse;
  }, [selectedWarehouse]);

  useEffect(() => {
    currentUserRef.current = currentUser;
  }, [currentUser]);

  useEffect(() => {
    voiceStepRef.current = voiceStep;
  }, [voiceStep]);

  useEffect(() => {
    if (!draft.customer_id) {
      return;
    }
    let active = true;
    fetchCustomerHistory(draft.customer_id)
      .then(data => {
        if (active) setCustomerHistory(data);
      })
      .catch(() => {
        if (active) setCustomerHistory(null);
      });
    return () => {
      active = false;
    };
  }, [draft.customer_id]);

  // Network online/offline listeners
  useEffect(() => {
    const goOnline = () => setIsOnline(true);
    const goOffline = () => setIsOnline(false);
    window.addEventListener('online', goOnline);
    window.addEventListener('offline', goOffline);
    return () => {
      window.removeEventListener('online', goOnline);
      window.removeEventListener('offline', goOffline);
    };
  }, []);

  const applyServerResponse = useCallback((response: VoiceProcessResponse, userEcho?: string) => {
    setVoiceStep(response.step);
    setSpeechFeedback(response.speech_response);
    setDraft(response.draft);
    setClarifications(response.clarifications || []);
    setStockValidation(response.stock_validation || null);
    setCreditValidation(response.credit_validation || null);
    setRequiresApproval(response.requires_approval);
    setRiskTier(response.risk_tier || (response.requires_approval ? 'HIGH_RISK_EXCEPTION' : 'LOW_RISK_ROUTINE'));
    setRiskReasons(response.risk_reasons || []);
    setCanConfirm(response.can_confirm);
    // Preserve editable transcript when input failed / unclear so user can manually fix it
    if (response.step === 'FAILED') {
      setEditableTranscript(response.transcript);
    } else {
      setEditableTranscript('');
    }
    setTypedInput('');
    setIdempotencyKey(`VOICE-${Date.now()}-${response.draft.customer_id || 0}`);

    const sysTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    setHistory(prev => [
      ...prev,
      ...(userEcho ? [{ sender: 'user' as const, text: userEcho, time: sysTime }] : []),
      { sender: 'system' as const, text: response.speech_response, time: sysTime }
    ]);

    speechManager.speak(response.speech_response);
  }, []);

  const handleExecuteInstruction = useCallback(async (
    textToProcess: string,
    options?: { audioDerived?: boolean; audioUncertain?: boolean },
  ) => {
    const cleaned = textToProcess.trim();
    if (!cleaned) return;

    speechManager.stopListening();
    setVoiceStep('PARSING');
    setVoiceError(null);

    if (!navigator.onLine) {
      setVoiceStep('FAILED');
      setEditableTranscript(cleaned);
      const offlineMsg = 'Network offline hai. Draft safe hai — internet aane par dubara send karein.';
      setVoiceError(offlineMsg);
      setSpeechFeedback(offlineMsg);
      return;
    }

    const userTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    setHistory(prev => [...prev, { sender: 'user', text: cleaned, time: userTime }]);

    try {
      setVoiceStep('RESOLVING');
      const response = await processVoiceInput(
        cleaned,
        draftRef.current,
        selectedWarehouseRef.current?.id,
        options,
      );
      applyServerResponse(response);
    } catch (err: any) {
      setVoiceStep('FAILED');
      setEditableTranscript(cleaned);
      const errMsg = err.message || 'Processing failed';
      setVoiceError(`${errMsg} — Draft preserved below for editing.`);
      setSpeechFeedback('Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.');
      speechManager.speak('Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.');
    }
  }, [applyServerResponse]);

  const executeRef = useRef(handleExecuteInstruction);
  useEffect(() => {
    executeRef.current = handleExecuteInstruction;
  }, [handleExecuteInstruction]);

  // Setup Web Speech API callbacks ONCE on mount so listening isn't killed on state updates
  useEffect(() => {
    speechManager.setCallbacks(
      (text: string, isFinal: boolean) => {
        setEditableTranscript(text);
        if (isFinal) {
          setVoiceStep('TRANSCRIBING');
          executeRef.current(text);
        }
      },
      (error: string) => {
        setVoiceError(error);
        setIsListening(false);
        setVoiceStep('FAILED');
      },
      (listening: boolean) => {
        setIsListening(listening);
        if (listening) {
          setVoiceStep('LISTENING');
        } else if (voiceStepRef.current === 'LISTENING') {
          setVoiceStep('TRANSCRIBING');
        }
      },
      (speaking: boolean) => {
        setIsSpeaking(speaking);
      }
    );

    return () => {
      speechManager.stopListening();
      speechManager.cancelSpeaking();
    };
  }, []);

  // Recover persistent server draft on mount if user doesn't already have an active draft loaded
  useEffect(() => {
    let active = true;
    fetchCurrentDraft()
      .then((res) => {
        if (!active || !res || !res.draft) return;
        if (res.draft.customer_id || (res.draft.items && res.draft.items.length > 0)) {
          setDraft(res.draft);
          setVoiceStep(res.step);
          setSpeechFeedback(res.speech_response);
          setClarifications(res.clarifications || []);
          setStockValidation(res.stock_validation || null);
          setCreditValidation(res.credit_validation || null);
          setRequiresApproval(res.requires_approval);
          setCanConfirm(res.can_confirm);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // Handle initial prefilled query from Inventory "Order Banao" button
  useEffect(() => {
    if (initialProductQuery) {
      queueMicrotask(() => {
        executeRef.current(initialProductQuery);
        onConsumeInitialQuery?.();
      });
    }
  }, [initialProductQuery, onConsumeInitialQuery]);

  const handleToggleMic = () => {
    setVoiceError(null);
    if (isSpeaking) {
      speechManager.cancelSpeaking();
    }
    if (!isListening) {
      speechManager.startListening();
    } else {
      speechManager.stopListening();
      if (editableTranscript.trim()) {
        handleExecuteInstruction(editableTranscript);
      } else {
        setVoiceStep('FAILED');
        setSpeechFeedback('Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.');
      }
    }
  };

  const handleToggleLocalAudioCapture = async () => {
    setVoiceError(null);
    if (isSpeaking) speechManager.cancelSpeaking();

    if (isRecordingAudio && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setIsRecordingAudio(false);
      return;
    }

    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setVoiceError('Browser audio recording supported nahi hai. Local audio file upload ya typing use karein.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      audioChunksRef.current = [];
      recorder.ondataavailable = (ev: BlobEvent) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach(t => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size === 0) return;
        setVoiceStep('TRANSCRIBING');
        try {
          const stt = await transcribeAudioBlob(blob, 'mic-note.webm');
          if (stt.no_speech || !stt.transcript.trim()) {
            setSpeechNumericWarnings([]);
            setVoiceStep('FAILED');
            setSpeechFeedback('Awaaz clear nahi aayi (no speech detected).');
            return;
          }
          setEditableTranscript(stt.transcript);
          if (stt.requires_numeric_confirmation && stt.uncertainty_reasons?.length) {
            setSpeechNumericWarnings(stt.uncertainty_reasons);
            setVoiceStep('CLARIFICATION');
            setSpeechFeedback('Speech mein number/quantity verify karein aur Apply dabayein.');
            return;
          }
          setSpeechNumericWarnings([]);
          handleExecuteInstruction(stt.transcript, { audioDerived: true, audioUncertain: Boolean(stt.requires_numeric_confirmation) });
        } catch (err: any) {
          setVoiceStep('FAILED');
          setVoiceError(err.message || 'Local STT transcription failed');
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setIsRecordingAudio(true);
      setVoiceStep('LISTENING');
    } catch {
      setVoiceError('Microphone access denied. Type ya upload audio file karein.');
    }
  };

  const handleUploadAudioFile = async (file: File) => {
    setVoiceError(null);
    if (isSpeaking) speechManager.cancelSpeaking();
    setVoiceStep('TRANSCRIBING');
    try {
      const stt = await transcribeAudioBlob(file, file.name);
      if (stt.no_speech || !stt.transcript.trim()) {
        setSpeechNumericWarnings([]);
        setVoiceStep('FAILED');
        setSpeechFeedback('Audio mein clear speech nahi mili.');
        return;
      }
      setEditableTranscript(stt.transcript);
      if (stt.requires_numeric_confirmation && stt.uncertainty_reasons?.length) {
        setSpeechNumericWarnings(stt.uncertainty_reasons);
        setVoiceStep('CLARIFICATION');
        setSpeechFeedback('Speech mein number/quantity verify karein aur Apply dabayein.');
        return;
      }
      setSpeechNumericWarnings([]);
      await handleExecuteInstruction(stt.transcript, { audioDerived: true, audioUncertain: Boolean(stt.requires_numeric_confirmation) });
    } catch (err: any) {
      setVoiceStep('FAILED');
      setVoiceError(err.message || 'Audio upload transcription failed');
    }
  };

  const handleSubmitWhatsAppText = async () => {
    const cleaned = whatsAppText.trim();
    if (!cleaned) return;
    setVoiceError(null);
    setOcrUncertainFields([]);
    setVoiceStep('PARSING');
    try {
      const res = await submitWhatsAppIntake(cleaned, draft.draft_id, selectedWarehouse?.id);
      setShowWhatsAppPaste(false);
      setWhatsAppText('');
      applyServerResponse(res.voice_response, `[WhatsApp] ${cleaned}`);
    } catch (err: any) {
      setVoiceStep('FAILED');
      setVoiceError(err.message || 'WhatsApp intake failed');
    }
  };

  const handleUploadSlipPhoto = async (file: File) => {
    setVoiceError(null);
    setOcrUncertainFields([]);
    setVoiceStep('TRANSCRIBING');
    try {
      const res = await submitSlipOcrIntake(file, draft.draft_id, selectedWarehouse?.id);
      setOcrUncertainFields(res.ocr?.uncertain_fields || []);
      applyServerResponse(res.voice_response, `[Slip OCR ${res.ocr?.mean_confidence ?? 0}%] ${res.ocr?.extracted_text || ''}`);
    } catch (err: any) {
      setVoiceStep('FAILED');
      setVoiceError(err.message || 'Handwritten slip OCR failed');
    }
  };

  const handleSelectClarification = async (option: ClarificationOption) => {
    try {
      setVoiceError(null);
      setVoiceStep('RESOLVING');
      const response = await applyClarification(
        option.field,
        option.value,
        draft,
        option.item_index
      );
      applyServerResponse(response, `Selected: ${option.label}`);
    } catch (err: any) {
      setVoiceStep('FAILED');
      setVoiceError(err.message || 'Failed to apply clarification');
    }
  };

  const handleUpdateDraftItemQty = async (idx: number, nextQty: number) => {
    if (!draft.draft_id || nextQty <= 0) return;
    try {
      setVoiceError(null);
      const response = await patchDraftItem(draft.draft_id, idx, nextQty, 'PCS', draft.version);
      applyServerResponse(response);
    } catch (err: any) {
      setVoiceError(err.message || 'Failed to update line item');
    }
  };

  const handleVerifyDraftItemQty = async (idx: number) => {
    if (!draft.draft_id) return;
    try {
      setVoiceError(null);
      const response = await verifyDraftItemQuantity(draft.draft_id, idx, draft.version);
      applyServerResponse(response);
    } catch (err: any) {
      setVoiceError(err.message || 'Failed to verify quantity');
    }
  };

  const handleRemoveDraftItem = async (idx: number) => {
    if (!draft.draft_id) {
      const nextItems = draft.items.filter((_, i) => i !== idx);
      setDraft({ ...draft, items: nextItems });
      return;
    }
    try {
      setVoiceError(null);
      const response = await deleteDraftItem(draft.draft_id, idx, draft.version);
      applyServerResponse(response);
    } catch (err: any) {
      setVoiceError(err.message || 'Failed to remove line item');
    }
  };

  const handlePhysicalConfirmOrder = async () => {
    if (!draft.customer_id || !draft.warehouse_id || draft.items.length === 0) {
      setVoiceError('Invalid order draft. Missing customer, warehouse, or items.');
      return;
    }
    if (draft.items.some(it => it.quantity_needs_review)) {
      setVoiceError('Audio-derived quantities require explicit verification before confirming.');
      return;
    }
    if (isCommitting || completedOrder) return;

    setIsCommitting(true);
    setVoiceStep('COMMITTING');
    setVoiceError(null);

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
        idempotency_key: idempotencyKey,
        draft_id: draft.draft_id,
      };

      const created = await createOrder(orderPayload);
      setIsCommitting(false);
      setCompletedOrder(created);
      onOrderCreated(created);
      try {
        localStorage.removeItem(DRAFT_STORAGE_KEY);
      } catch {
        // ignore
      }

      const successMsg = created.approval_required
        ? `Order ${created.order_number} credit limit breach ke kaaran owner approval ke liye bhej diya gaya hai.`
        : `Order successfully create ho gaya. Order number ${created.order_number}.`;

      setSpeechFeedback(successMsg);
      speechManager.speak(successMsg);
      setVoiceStep('COMPLETED');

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

  const handleResetDraft = () => {
    if (draft.draft_id) {
      cancelServerDraft(draft.draft_id).catch(() => {});
    }
    setDraft(buildEmptyDraft(selectedWarehouse));
    setIdempotencyKey(`VOICE-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    setClarifications([]);
    setStockValidation(null);
    setCreditValidation(null);
    setRequiresApproval(false);
    setCanConfirm(false);
    setCompletedOrder(null);
    setEditableTranscript('');
    setTypedInput('');
    setVoiceError(null);
    setVoiceStep('IDLE');
    setSpeechFeedback('Namaste! Apna order boliye.');
    try {
      localStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch {
      // ignore
    }
    speechManager.speak('Draft reset ho gaya. Naya order boliye.');
  };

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
    <div className="space-y-6 pb-16 sm:pb-0">
      {/* Offline Warning Banner */}
      {!isOnline && (
        <div className="p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-center space-x-2 text-xs text-red-800 font-bold">
          <WifiOff className="w-4 h-4 text-red-600 shrink-0" />
          <span>Offline Detected — Your active order draft is preserved locally and will not be lost.</span>
        </div>
      )}

      {/* Top Voice Header with State Stepper */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center space-x-2">
              <span className="text-xs font-bold uppercase tracking-wider text-blue-600">Voice Workspace Terminal</span>
              <span className="text-slate-300">•</span>
              <span className={`text-xs font-extrabold px-2.5 py-0.5 rounded-full ${
                voiceStep === 'COMPLETED' ? 'bg-emerald-100 text-emerald-800' :
                voiceStep === 'FAILED' ? 'bg-red-100 text-red-800' :
                voiceStep === 'APPROVAL_REQUIRED' || voiceStep === 'STOCK_ISSUE' ? 'bg-amber-100 text-amber-800' :
                voiceStep === 'CLARIFICATION' ? 'bg-purple-100 text-purple-800' :
                voiceStep === 'LISTENING' ? 'bg-blue-600 text-white animate-pulse' :
                'bg-slate-100 text-slate-700'
              }`}>
                STATE: {voiceStep}
              </span>
            </div>
            <h1 className="text-xl font-black text-slate-900 mt-1">Delhi NCR Counter Sales Execution</h1>
          </div>

          <div className="flex items-center space-x-3 bg-blue-50/80 border border-blue-200 rounded-xl px-4 py-2.5 text-xs text-blue-900 max-w-xl">
            <Volume2 className="w-5 h-5 text-blue-600 shrink-0" />
            <span className="font-semibold">{speechFeedback}</span>
          </div>
        </div>

        {/* State Machine Stepper */}
        <div className="flex items-center gap-1 overflow-x-auto pt-2 border-t border-slate-100 text-[10px] font-bold">
          {PIPELINE_STEPS.map(step => {
            const active =
              voiceStep === step ||
              (step === 'VALIDATING' && (voiceStep === 'VALIDATED' || voiceStep === 'APPROVAL_REQUIRED' || voiceStep === 'STOCK_ISSUE'));
            return (
              <span
                key={step}
                className={`px-2 py-0.5 rounded whitespace-nowrap ${
                  active ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-400'
                }`}
              >
                {step}
              </span>
            );
          })}
        </div>
      </div>

      {/* Main Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column */}
        <div className="lg:col-span-7 min-w-0 space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm flex flex-col items-center text-center relative overflow-hidden">
            {isListening && (
              <div className="flex items-center space-x-1.5 mb-3 h-8">
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-1"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-2"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-3"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-4"></span>
                <span className="w-1.5 bg-blue-600 rounded-full voice-bar-5"></span>
              </div>
            )}

            <button
              onClick={handleToggleMic}
              aria-label={isListening ? 'Stop microphone' : 'Start microphone'}
              className={`w-24 h-24 rounded-full flex items-center justify-center transition-all shadow-xl ${
                isListening
                  ? 'bg-red-500 text-white shadow-red-500/30 scale-105 animate-pulse'
                  : 'bg-blue-600 text-white shadow-blue-500/25 hover:bg-blue-700 hover:scale-105 active:scale-95'
              }`}
            >
              {isListening ? <MicOff className="w-10 h-10" /> : <Mic className="w-10 h-10" />}
            </button>

            <span className="mt-3 text-sm font-bold text-slate-800">
              {isListening || isRecordingAudio ? 'Suniye... Bolna band karne par tap karein' : isSpeaking ? 'System bol raha hai (tap mic to interrupt)' : 'Tap to Speak (Hindi / Hinglish / English)'}
            </span>
            <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
              <button
                type="button"
                onClick={handleToggleLocalAudioCapture}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border transition-colors ${
                  isRecordingAudio
                    ? 'bg-red-50 border-red-300 text-red-700'
                    : 'bg-slate-50 border-slate-200 hover:bg-slate-100 text-slate-700'
                }`}
              >
                {isRecordingAudio ? 'Stop Offline Whisper Rec' : 'Offline Whisper Mic'}
              </button>
              <label className="px-2.5 py-1 rounded-lg text-[11px] font-bold border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 cursor-pointer">
                Upload Voice Note (.wav/.webm)
                <input
                  type="file"
                  accept=".wav,.webm,.ogg,.mp3,.m4a,.mp4,.aac,audio/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadAudioFile(f);
                    e.currentTarget.value = '';
                  }}
                />
              </label>
              <button
                type="button"
                onClick={() => setShowWhatsAppPaste(prev => !prev)}
                className="px-2.5 py-1 rounded-lg text-[11px] font-bold border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-emerald-800"
              >
                WhatsApp Order Paste
              </button>
              <label className="px-2.5 py-1 rounded-lg text-[11px] font-bold border border-purple-200 bg-purple-50 hover:bg-purple-100 text-purple-800 cursor-pointer">
                Slip OCR Photo
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.bmp,image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadSlipPhoto(f);
                    e.currentTarget.value = '';
                  }}
                />
              </label>
            </div>
            {showWhatsAppPaste && (
              <div className="mt-3 w-full p-3 bg-emerald-50/70 border border-emerald-200 rounded-xl text-left space-y-2">
                <div className="text-[11px] font-bold text-emerald-900 uppercase">WhatsApp Multiline Message Simulator</div>
                <textarea
                  rows={3}
                  value={whatsAppText}
                  onChange={(e) => setWhatsAppText(e.target.value)}
                  placeholder={"Sharma Traders\n- 10 Philips 18W cool white panel\n- 15 Havells 36W batten"}
                  className="w-full bg-white border border-emerald-200 rounded-lg px-3 py-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <div className="flex justify-end space-x-2">
                  <button
                    type="button"
                    onClick={() => setShowWhatsAppPaste(false)}
                    className="px-2.5 py-1 text-xs font-bold text-slate-600"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleSubmitWhatsAppText}
                    className="px-3 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold"
                  >
                    Extract WhatsApp Draft
                  </button>
                </div>
              </div>
            )}
            {speechNumericWarnings.length > 0 && (
              <div className="mt-3 w-full p-2.5 bg-amber-50 border border-amber-300 rounded-lg text-[11px] text-amber-900 text-left space-y-1.5">
                <div className="font-bold">Verify Heard Quantities Before Processing:</div>
                <ul className="list-disc pl-4 space-y-0.5">
                  {speechNumericWarnings.map((reason, idx) => (
                    <li key={idx}>{reason}</li>
                  ))}
                </ul>
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => {
                      const txt = editableTranscript.trim();
                      setSpeechNumericWarnings([]);
                      if (txt) handleExecuteInstruction(txt, { audioDerived: true, audioUncertain: true });
                    }}
                    className="px-2.5 py-1 bg-amber-600 hover:bg-amber-700 text-white rounded text-[11px] font-bold"
                  >
                    Confirm &amp; Execute Transcript
                  </button>
                </div>
              </div>
            )}
            {ocrUncertainFields.length > 0 && (
              <div className="mt-3 w-full p-2.5 bg-amber-50 border border-amber-300 rounded-lg text-[11px] text-amber-900 text-left">
                <span className="font-bold">OCR Verification Needed: </span>
                {ocrUncertainFields.map((u, idx) => (
                  <span key={idx} className="mr-2">
                    {u.line ? `Line ${u.line} ("${u.text}")` : u.detail || u.reason}
                  </span>
                ))}
              </div>
            )}
            <p className="text-xs text-slate-500 max-w-md mt-2">
              "Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se."
            </p>

            {voiceError && (
              <div className="mt-3 w-full p-3 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700 flex items-center space-x-2 text-left">
                <AlertCircle className="w-4 h-4 shrink-0 text-red-500" />
                <span>{voiceError}</span>
              </div>
            )}

            {/* Editable Live / Captured Transcript Box */}
            {(editableTranscript || isListening) && (
              <div className="mt-4 w-full bg-slate-50 border border-slate-200 rounded-xl p-3 text-left space-y-2">
                <div className="flex items-center justify-between text-[11px] font-bold text-slate-500 uppercase">
                  <span className="flex items-center space-x-1">
                    <Edit3 className="w-3 h-3 text-blue-600" />
                    <span>Editable Voice Transcript</span>
                  </span>
                  <span>Edit & re-submit if misheard</span>
                </div>
                <div className="flex items-center space-x-2">
                  <input
                    type="text"
                    value={editableTranscript}
                    onChange={(e) => setEditableTranscript(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && editableTranscript.trim()) {
                        handleExecuteInstruction(editableTranscript);
                      }
                    }}
                    placeholder="Listening for Hinglish speech..."
                    className="flex-1 bg-white border border-slate-200 rounded-lg px-3 py-2 text-xs font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    onClick={() => handleExecuteInstruction(editableTranscript)}
                    disabled={!editableTranscript.trim()}
                    className="px-3 py-2 bg-blue-600 disabled:bg-slate-200 text-white rounded-lg text-xs font-bold"
                  >
                    Process
                  </button>
                </div>
              </div>
            )}

            {/* Wispr Flow & Typing Fallback */}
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
                  <span>Wispr Flow Dictation Mode</span>
                  <span className={`text-[10px] px-1.5 py-0.2 rounded ${wisprFlowMode ? 'bg-blue-700 text-white' : 'bg-slate-200'}`}>
                    {wisprFlowMode ? 'ACTIVE' : 'ENABLE'}
                  </span>
                </button>

                <span className="text-[11px] text-slate-400 hidden sm:inline">
                  Mic • Wispr Flow • Keyboard Fallback
                </span>
              </div>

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
                  className="max-w-full text-left text-xs bg-slate-50 hover:bg-blue-50 hover:border-blue-200 border border-slate-200 rounded-lg p-2 transition-all flex items-center gap-2 group"
                >
                  <span className="font-bold text-slate-800 group-hover:text-blue-700 shrink-0">{preset.title}:</span>
                  <span className="text-slate-500 font-mono text-[11px] truncate min-w-0 flex-1 sm:flex-initial sm:max-w-[200px]">{preset.text}</span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-100 text-blue-700 shrink-0">
                    {preset.tag}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Clarification Cards */}
          {clarifications.length > 0 && (
            <div className="bg-purple-50/70 border border-purple-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center space-x-2 text-purple-900 font-bold text-sm mb-2">
                <HelpCircle className="w-4 h-4 text-purple-600" />
                <span>Clarification Required</span>
              </div>
              <p className="text-xs text-purple-800 mb-3">
                Exact SKU, Customer, ya Quantity confirm karne ke liye option chunein:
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
                      <span>Select {opt.field}</span>
                      <ArrowRight className="w-3 h-3 ml-1" />
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Conversation History */}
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
            </div>
          </div>
        </div>

        {/* Right Column: Order Draft Preview & Validations */}
        <div className="lg:col-span-5 min-w-0 space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <div className="flex items-center space-x-2">
                  <span className="text-xs font-semibold text-slate-400 uppercase">Live Sales Draft</span>
                  {draft.items.length > 0 && (
                    <span className={`text-[10px] font-extrabold px-2 py-0.5 rounded-full ${
                      riskTier === 'HIGH_RISK_EXCEPTION'
                        ? 'bg-amber-100 text-amber-800'
                        : riskTier === 'CLARIFICATION_REQUIRED'
                        ? 'bg-purple-100 text-purple-800'
                        : 'bg-emerald-100 text-emerald-800'
                    }`}>
                      {riskTier}
                    </span>
                  )}
                </div>
                <h2 className="text-base font-black text-slate-900">Transaction Summary</h2>
                {riskReasons.length > 0 && draft.items.length > 0 && (
                  <div className="text-[10px] text-slate-500 mt-0.5">
                    {riskReasons.join(' • ')}
                  </div>
                )}
              </div>
              <button
                onClick={handleResetDraft}
                className="text-xs text-red-600 hover:text-red-700 font-bold flex items-center space-x-1"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            </div>

            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50">
                <div className="flex items-center space-x-2 text-slate-600">
                  <User className="w-4 h-4 text-slate-400" />
                  <span className="font-semibold">Customer:</span>
                </div>
                <span className="font-bold text-slate-900">
                  {draft.customer_name || <span className="text-slate-400 font-normal">Pending identification</span>}
                </span>
              </div>

              <div className="flex items-center justify-between p-2.5 rounded-lg bg-slate-50">
                <div className="flex items-center space-x-2 text-slate-600">
                  <Building className="w-4 h-4 text-slate-400" />
                  <span className="font-semibold">Godown:</span>
                </div>
                <span className="font-bold text-slate-900">
                  {draft.warehouse_name || 'Bawana Industrial Godown'}
                </span>
              </div>

              {customerHistory && Array.isArray(customerHistory.frequent_skus) && customerHistory.frequent_skus.length > 0 && (
                <div className="p-2.5 rounded-lg bg-blue-50/60 border border-blue-100 space-y-1.5">
                  <div className="text-[10px] font-bold text-blue-700 uppercase">
                    Customer Frequent SKUs (Add via Voice or Tap)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {customerHistory.frequent_skus.slice(0, 3).map(s => (
                      <button
                        key={s.product_id}
                        type="button"
                        onClick={() => handleExecuteInstruction(`add 10 ${s.sku}`)}
                        className="px-2 py-1 rounded bg-white border border-blue-200 hover:border-blue-400 text-[10px] font-semibold text-blue-800"
                      >
                        + {s.brand} {s.wattage ? `${s.wattage}W` : ''} ({s.total_qty} ordered)
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="pt-2">
                <div className="text-[11px] font-bold text-slate-400 uppercase mb-2">Order Items</div>
                {draft.items.length > 0 ? (
                  draft.items.map((it, idx) => (
                    <div
                      key={idx}
                      className={`p-3 border rounded-xl space-y-1.5 mb-2 ${
                        it.quantity_needs_review
                          ? 'border-amber-400 bg-amber-50/70'
                          : 'border-slate-200 bg-slate-50/50'
                      }`}
                    >
                      <div className="flex justify-between items-start">
                        <div>
                          <div className="font-bold text-slate-900 text-sm flex items-center gap-1.5 flex-wrap">
                            <span>{it.brand} {it.wattage}W ({it.color_cct || 'Pending CCT'})</span>
                            {it.quantity_needs_review && (
                              <span className="px-1.5 py-0.5 rounded bg-amber-200 text-amber-900 text-[10px] font-extrabold">
                                Verify Qty
                              </span>
                            )}
                          </div>
                          <div className="text-xs text-slate-500 font-mono">{it.sku || 'Pending SKU'}</div>
                        </div>
                        <div className="text-right">
                          <span className="font-extrabold text-sm text-slate-900">₹{Number(it.total_price).toLocaleString('en-IN')}</span>
                          <div className="text-[10px] text-slate-400">@ ₹{it.unit_price}/pc</div>
                        </div>
                      </div>
                      <div className="flex items-center justify-between text-xs pt-1 border-t border-slate-100 text-slate-600">
                        <span>Quantity: <strong>{it.quantity} PCS</strong> {it.cartons ? `(${it.cartons} Cartons)` : ''}</span>
                        <div className="flex items-center space-x-1.5">
                          {draft.draft_id && it.resolved && it.quantity_needs_review && it.quantity > 0 && (
                            <button
                              type="button"
                              aria-label={`Verify quantity line ${idx + 1}`}
                              onClick={() => handleVerifyDraftItemQty(idx)}
                              className="px-2 py-0.5 rounded bg-amber-600 hover:bg-amber-700 text-white font-bold text-[11px]"
                            >
                              Verify Qty
                            </button>
                          )}
                          {draft.draft_id && it.resolved && (
                            <>
                              <button
                                type="button"
                                aria-label={`Decrease quantity line ${idx + 1}`}
                                onClick={() => handleUpdateDraftItemQty(idx, Math.max(1, it.quantity - 5))}
                                className="px-1.5 py-0.5 rounded border border-slate-200 bg-white hover:bg-slate-100 font-bold text-[11px]"
                              >
                                -5
                              </button>
                              <button
                                type="button"
                                aria-label={`Increase quantity line ${idx + 1}`}
                                onClick={() => handleUpdateDraftItemQty(idx, it.quantity + 5)}
                                className="px-1.5 py-0.5 rounded border border-slate-200 bg-white hover:bg-slate-100 font-bold text-[11px]"
                              >
                                +5
                              </button>
                            </>
                          )}
                          <button
                            type="button"
                            aria-label={`Remove line ${idx + 1}`}
                            onClick={() => handleRemoveDraftItem(idx)}
                            className="p-1 text-red-500 hover:bg-red-50 rounded"
                            title="Remove item"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                      {it.notes && <div className="text-slate-400 italic text-[11px]">{it.notes}</div>}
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
                <span>₹{Number(draft.subtotal).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>GST (18% Intrastate CGST+SGST)</span>
                <span>₹{Number(draft.gst_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
              <div className="flex justify-between text-sm font-black text-slate-900 pt-2 border-t border-slate-200">
                <span>Total Amount (INR)</span>
                <span>₹{Number(draft.total_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</span>
              </div>
            </div>

            {/* Stock Validation with Partial / Alt Godown Actions */}
            {stockValidation && (
              <div className={`p-3 rounded-xl border text-xs ${
                stockValidation.is_sufficient ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : 'bg-amber-50 border-amber-200 text-amber-800'
              }`}>
                <div className="flex items-center space-x-2 font-bold mb-1">
                  {stockValidation.is_sufficient ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : <AlertCircle className="w-4 h-4 text-amber-600" />}
                  <span>Inventory Stock Validation</span>
                </div>
                <div className="text-[11px] space-y-1">
                  <div>Requested: {stockValidation.requested_qty} pcs | Available: <strong>{stockValidation.available_stock} pcs</strong></div>
                  <div className="text-slate-500 text-[10px]">
                    Formula: On-Hand ({stockValidation.on_hand}) − Reserved ({stockValidation.reserved}) − Damaged ({stockValidation.damaged}) − Blocked ({stockValidation.blocked})
                  </div>

                  {!stockValidation.is_sufficient && (
                    <div className="pt-2 flex flex-wrap gap-2">
                      {stockValidation.available_stock > 0 && (
                        <button
                          onClick={() => handleSelectClarification({
                            field: 'quantity',
                            label: `Partial Order (${stockValidation.available_stock} pcs)`,
                            value: stockValidation.available_stock,
                            confidence: 100
                          })}
                          className="px-2.5 py-1.5 bg-amber-600 hover:bg-amber-700 text-white rounded-lg font-bold text-[11px]"
                        >
                          Use Partial ({stockValidation.available_stock} pcs)
                        </button>
                      )}
                      {stockValidation.alternative_warehouses.map(alt => (
                        <button
                          key={alt.warehouse_id}
                          onClick={() => handleSelectClarification({
                            field: 'warehouse',
                            label: `${alt.warehouse_name} (${alt.available_stock} pcs)`,
                            value: alt.warehouse_id,
                            confidence: 100
                          })}
                          className="px-2.5 py-1.5 bg-white border border-amber-300 hover:bg-amber-100 text-amber-900 rounded-lg font-bold text-[11px]"
                        >
                          Switch to {alt.warehouse_code} ({alt.available_stock} pcs)
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Credit Validation */}
            {creditValidation && (
              <div className={`p-3 rounded-xl border text-xs ${
                creditValidation.is_breached ? 'bg-amber-50 border-amber-300 text-amber-900' : 'bg-emerald-50 border-emerald-200 text-emerald-800'
              }`}>
                <div className="flex items-center space-x-2 font-bold mb-1">
                  {creditValidation.is_breached ? <ShieldAlert className="w-4 h-4 text-amber-600" /> : <ShieldCheck className="w-4 h-4 text-emerald-600" />}
                  <span>Credit Limit Check</span>
                </div>
                <div className="text-[11px] space-y-0.5">
                  <div>Credit Limit: ₹{Number(creditValidation.credit_limit).toLocaleString('en-IN')} | Outstanding: ₹{Number(creditValidation.outstanding_balance).toLocaleString('en-IN')}</div>
                  <div>Projected: ₹{Number(creditValidation.projected_balance).toLocaleString('en-IN')}</div>
                  {creditValidation.is_breached && (
                    <div className="text-red-700 font-bold mt-1">
                      Breach Amount: ₹{Number(creditValidation.breach_amount).toLocaleString('en-IN')}. Requires Owner Approval!
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* SEPARATE PHYSICAL CONFIRM BUTTON */}
            <div className="pt-2">
              <button
                onClick={handlePhysicalConfirmOrder}
                disabled={!canConfirm || isCommitting || !!completedOrder || draft.items.length === 0 || draft.items.some(it => it.quantity_needs_review)}
                className={`w-full py-3.5 px-4 rounded-xl font-black text-sm flex items-center justify-center space-x-2 transition-all shadow-md ${
                  requiresApproval
                    ? 'bg-amber-500 hover:bg-amber-600 text-white shadow-amber-500/20'
                    : canConfirm && !completedOrder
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
                  <span className="font-bold text-blue-600">{completedOrder.tally_status || 'PENDING'}</span>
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
