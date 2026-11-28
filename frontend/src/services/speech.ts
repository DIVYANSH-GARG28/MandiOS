// Browser Web Speech Recognition & Speech Synthesis Utility with Mutual Recording/TTS Lock

export class SpeechManager {
  private recognition: any = null;
  private isListening: boolean = false;
  private isSpeaking: boolean = false;
  private isSupported: boolean = false;
  private onTranscriptCallback: ((transcript: string, isFinal: boolean) => void) | null = null;
  private onErrorCallback: ((error: string) => void) | null = null;
  private onStateChangeCallback: ((listening: boolean) => void) | null = null;
  private onSpeakingChangeCallback: ((speaking: boolean) => void) | null = null;

  constructor() {
    const SpeechRecognition =
      typeof window !== 'undefined'
        ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
        : null;
    if (SpeechRecognition) {
      this.isSupported = true;
      this.recognition = new SpeechRecognition();
      this.recognition.continuous = true;
      this.recognition.interimResults = true;
      this.recognition.lang = 'hi-IN';

      this.recognition.onresult = (event: any) => {
        let interimTranscript = '';
        let finalTranscript = '';

        for (let i = event.resultIndex; i < event.results.length; ++i) {
          if (event.results[i].isFinal) {
            finalTranscript += event.results[i][0].transcript;
          } else {
            interimTranscript += event.results[i][0].transcript;
          }
        }

        const currentText = finalTranscript || interimTranscript;
        if (currentText && this.onTranscriptCallback) {
          this.onTranscriptCallback(currentText, !!finalTranscript);
        }
      };

      this.recognition.onerror = (event: any) => {
        if (event.error === 'not-allowed') {
          this.onErrorCallback?.('Microphone permission denied. Kripya browser settings mein microphone allow karein ya text box use karein.');
        } else if (event.error !== 'no-speech') {
          this.onErrorCallback?.(`Speech error: ${event.error}`);
        }
        this.stopListening();
      };

      this.recognition.onend = () => {
        this.isListening = false;
        this.onStateChangeCallback?.(false);
      };
    } else {
      this.isSupported = false;
    }
  }

  public checkSupport(): boolean {
    return this.isSupported;
  }

  public getIsSpeaking(): boolean {
    return this.isSpeaking;
  }

  public getIsListening(): boolean {
    return this.isListening;
  }

  public setCallbacks(
    onTranscript: (transcript: string, isFinal: boolean) => void,
    onError: (error: string) => void,
    onStateChange: (listening: boolean) => void,
    onSpeakingChange?: (speaking: boolean) => void
  ) {
    this.onTranscriptCallback = onTranscript;
    this.onErrorCallback = onError;
    this.onStateChangeCallback = onStateChange;
    if (onSpeakingChange) this.onSpeakingChangeCallback = onSpeakingChange;
  }

  public startListening(): boolean {
    // Mutual lock: immediately stop TTS before opening microphone to prevent echo feedback
    if (this.isSpeaking) {
      this.cancelSpeaking();
    }

    if (!this.isSupported || !this.recognition) {
      this.onErrorCallback?.('Web Speech API is not supported in this browser. Local audio upload ya keyboard typing use karein.');
      return false;
    }

    try {
      this.recognition.start();
      this.isListening = true;
      this.onStateChangeCallback?.(true);
      return true;
    } catch {
      return false;
    }
  }

  public stopListening() {
    if (this.recognition && this.isListening) {
      try {
        this.recognition.stop();
      } catch {
        // ignore
      }
      this.isListening = false;
      this.onStateChangeCallback?.(false);
    }
  }

  public toggleListening(): boolean {
    if (this.isListening) {
      this.stopListening();
      return false;
    }
    return this.startListening();
  }

  public speak(text: string, onEnd?: () => void) {
    if (typeof window === 'undefined' || !('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') {
      return;
    }

    // Mutual lock: never play TTS while actively capturing microphone audio
    if (this.isListening) {
      this.stopListening();
    }

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 1.0;
    utterance.pitch = 1.0;

    const voices = window.speechSynthesis.getVoices();
    const indianVoice = voices.find(v => v.lang.includes('hi') || v.lang.includes('IN') || v.name.toLowerCase().includes('india'));
    if (indianVoice) {
      utterance.voice = indianVoice;
    }

    this.isSpeaking = true;
    this.onSpeakingChangeCallback?.(true);

    const handleFinish = () => {
      this.isSpeaking = false;
      this.onSpeakingChangeCallback?.(false);
      onEnd?.();
    };

    utterance.onend = handleFinish;
    utterance.onerror = handleFinish;

    window.speechSynthesis.speak(utterance);
  }

  public cancelSpeaking() {
    this.isSpeaking = false;
    this.onSpeakingChangeCallback?.(false);
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }
}

export const speechManager = new SpeechManager();
