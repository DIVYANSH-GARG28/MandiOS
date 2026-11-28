// Browser Web Speech Recognition & Speech Synthesis Utility

export class SpeechManager {
  private recognition: any = null;
  private isListening: boolean = false;
  private isSupported: boolean = false;
  private onTranscriptCallback: ((transcript: string, isFinal: boolean) => void) | null = null;
  private onErrorCallback: ((error: string) => void) | null = null;
  private onStateChangeCallback: ((listening: boolean) => void) | null = null;

  constructor() {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      this.isSupported = true;
      this.recognition = new SpeechRecognition();
      this.recognition.continuous = true;
      this.recognition.interimResults = true;
      this.recognition.lang = 'hi-IN'; // Default to Indian Hindi / Hinglish recognition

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
        console.warn('SpeechRecognition error:', event.error);
        if (event.error === 'not-allowed') {
          if (this.onErrorCallback) {
            this.onErrorCallback('Microphone permission denied. Kripya browser settings mein microphone allow karein ya text box use karein.');
          }
        } else if (event.error !== 'no-speech') {
          if (this.onErrorCallback) {
            this.onErrorCallback(`Speech error: ${event.error}`);
          }
        }
        this.stopListening();
      };

      this.recognition.onend = () => {
        this.isListening = false;
        if (this.onStateChangeCallback) this.onStateChangeCallback(false);
      };
    } else {
      this.isSupported = false;
    }
  }

  public checkSupport(): boolean {
    return this.isSupported;
  }

  public setCallbacks(
    onTranscript: (transcript: string, isFinal: boolean) => void,
    onError: (error: string) => void,
    onStateChange: (listening: boolean) => void
  ) {
    this.onTranscriptCallback = onTranscript;
    this.onErrorCallback = onError;
    this.onStateChangeCallback = onStateChange;
  }

  public startListening(): boolean {
    if (!this.isSupported || !this.recognition) {
      if (this.onErrorCallback) {
        this.onErrorCallback('Web Speech API is not supported in this browser. Kripya Chrome/Edge use karein ya keyboard se type karein.');
      }
      return false;
    }

    // Cancel any active TTS speech so it doesn't overlap
    this.cancelSpeaking();

    try {
      this.recognition.start();
      this.isListening = true;
      if (this.onStateChangeCallback) this.onStateChangeCallback(true);
      return true;
    } catch (e: any) {
      console.warn('Failed to start speech recognition:', e);
      return false;
    }
  }

  public stopListening() {
    if (this.recognition && this.isListening) {
      try {
        this.recognition.stop();
      } catch (e) {
        // ignore
      }
      this.isListening = false;
      if (this.onStateChangeCallback) this.onStateChangeCallback(false);
    }
  }

  public toggleListening(): boolean {
    if (this.isListening) {
      this.stopListening();
      return false;
    } else {
      return this.startListening();
    }
  }

  public speak(text: string, onEnd?: () => void) {
    if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') return;

    // Stop existing speech
    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 1.0;
    utterance.pitch = 1.0;

    // Pick Indian English / Hindi voice if available
    const voices = window.speechSynthesis.getVoices();
    const indianVoice = voices.find(v => v.lang.includes('hi') || v.lang.includes('IN') || v.name.toLowerCase().includes('india'));
    if (indianVoice) {
      utterance.voice = indianVoice;
    }

    if (onEnd) {
      utterance.onend = onEnd;
    }

    window.speechSynthesis.speak(utterance);
  }

  public cancelSpeaking() {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }
}

export const speechManager = new SpeechManager();
