import '@testing-library/jest-dom/vitest';
import { vi } from 'vitest';

// Mock speechSynthesis and ResizeObserver for jsdom
Object.defineProperty(window, 'speechSynthesis', {
  writable: true,
  value: {
    speak: vi.fn(),
    cancel: vi.fn(),
    getVoices: vi.fn(() => []),
  },
});

(globalThis as any).SpeechSynthesisUtterance = class SpeechSynthesisUtterance {
  text: string;
  rate = 1;
  pitch = 1;
  voice: unknown = null;
  onend: (() => void) | null = null;
  constructor(text: string) {
    this.text = text;
  }
};

globalThis.ResizeObserver = class ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
};
