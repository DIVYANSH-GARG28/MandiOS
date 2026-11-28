import array
import os
import tempfile
import time
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Optional, Tuple

from pydantic import BaseModel

from app.core.config import settings

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".mp4", ".aac"}
DOMAIN_INITIAL_PROMPT = (
    "MandiFlow OS Delhi NCR electrical wholesale orders: "
    "Sharma Traders, Sharma Electricals, Gupta Light House, "
    "Philips 18W Cool White Warm White LED Panel, Havells 36W Batten, Syska, Crompton, "
    "Bawana godown, Bhagirath Palace hub, Noida depot, carton, pieces, nag, udhaar."
)


class SpeechTranscriptionResult(BaseModel):
    transcript: str
    language: str
    confidence: float
    vad_speech_ratio: float
    duration_ms: int
    engine_latency_ms: int
    provider: str
    no_speech: bool = False
    retention_deleted: bool = True


def analyze_wav_energy_vad(file_path: Path, rms_threshold: float = 220.0) -> Tuple[float, int, float]:
    """
    Lightweight frame energy VAD on PCM WAV files using stdlib array/wave.
    Returns (speech_frame_ratio, duration_ms, peak_rms).
    For non-WAV formats (e.g. WebM/Opus), returns (1.0, 0, rms_threshold) so Silero VAD handles decoding.
    """
    try:
        with wave.open(str(file_path), "rb") as wf:
            channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()
            if sample_rate <= 0 or n_frames <= 0 or sample_width != 2:
                return 1.0, 0, rms_threshold
            duration_ms = int((n_frames / sample_rate) * 1000)
            raw = wf.readframes(n_frames)
    except (wave.Error, EOFError):
        return 1.0, 0, rms_threshold

    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if channels > 1:
        samples = array.array("h", samples[::channels])
    if not samples:
        return 0.0, duration_ms, 0.0

    frame_size = max(1, int(sample_rate * 0.03))  # 30ms frames
    total_windows = 0
    speech_windows = 0
    peak_rms = 0.0

    for idx in range(0, len(samples), frame_size):
        chunk = samples[idx : idx + frame_size]
        if not chunk:
            continue
        sq_sum = sum(float(s) * float(s) for s in chunk)
        rms = (sq_sum / len(chunk)) ** 0.5
        if rms > peak_rms:
            peak_rms = rms
        total_windows += 1
        if rms >= rms_threshold:
            speech_windows += 1

    if total_windows == 0:
        return 0.0, duration_ms, 0.0
    return round(speech_windows / total_windows, 3), duration_ms, round(peak_rms, 2)


class SpeechProvider(ABC):
    @abstractmethod
    def transcribe_file(
        self, audio_path: Path, language_hint: Optional[str] = None
    ) -> SpeechTranscriptionResult:
        """Transcribe a local temporary audio file without retaining the audio."""


def _decode_audio_to_float32_16k(audio_path: Path):
    """Decode WAV or compressed audio into 16kHz mono float32 numpy array without relying on av's removed metadata_errors kwarg."""
    import numpy as np

    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                sample_rate = wf.getframerate()
                n_frames = wf.getnframes()
                if sample_width == 2 and sample_rate > 0 and n_frames > 0:
                    pcm = np.frombuffer(wf.readframes(n_frames), dtype=np.int16).astype(np.float32) / 32768.0
                    if channels > 1:
                        pcm = pcm.reshape(-1, channels).mean(axis=1)
                    if sample_rate != 16000 and len(pcm) > 0:
                        target_len = max(1, int(round(len(pcm) * 16000 / sample_rate)))
                        x_old = np.linspace(0.0, 1.0, len(pcm), endpoint=False)
                        x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
                        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
                    return pcm
        except (wave.Error, EOFError):
            pass

    import av

    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks = []
    with av.open(str(audio_path), mode="r") as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            return np.zeros((0,), dtype=np.float32)
        for frame in container.decode(stream):
            for out_frame in resampler.resample(frame):
                arr = out_frame.to_ndarray()
                chunks.append(arr.reshape(-1).astype(np.float32))
    return np.concatenate(chunks) if chunks else np.zeros((0,), dtype=np.float32)


class FasterWhisperSpeechProvider(SpeechProvider):
    """Local MIT-licensed faster-whisper provider with built-in ONNX Silero VAD."""

    _model_cache: Dict[Tuple[str, str], object] = {}

    def __init__(self, model_size: Optional[str] = None, cache_dir: Optional[str] = None):
        self.model_size = model_size or settings.WHISPER_MODEL_SIZE
        self.cache_dir = os.path.expanduser(cache_dir or settings.WHISPER_CACHE_DIR)

    def _get_model(self):
        key = (self.model_size, self.cache_dir)
        if key not in self._model_cache:
            from faster_whisper import WhisperModel

            os.makedirs(self.cache_dir, exist_ok=True)
            self._model_cache[key] = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                download_root=self.cache_dir,
            )
        return self._model_cache[key]

    def transcribe_file(
        self, audio_path: Path, language_hint: Optional[str] = None
    ) -> SpeechTranscriptionResult:
        t0 = time.perf_counter()
        speech_ratio, duration_ms, _peak_rms = analyze_wav_energy_vad(audio_path)
        if speech_ratio == 0.0:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return SpeechTranscriptionResult(
                transcript="",
                language=language_hint or "hi",
                confidence=0.0,
                vad_speech_ratio=0.0,
                duration_ms=duration_ms,
                engine_latency_ms=latency_ms,
                provider=f"faster-whisper-{self.model_size}",
                no_speech=True,
                retention_deleted=True,
            )

        lang_arg = None
        if language_hint and language_hint not in ("auto", "hi-en"):
            lang_arg = language_hint.split("-")[0].lower()

        audio_pcm = _decode_audio_to_float32_16k(audio_path)
        model = self._get_model()
        segments, info = model.transcribe(
            audio_pcm,
            language=lang_arg,
            vad_filter=True,
            initial_prompt=DOMAIN_INITIAL_PROMPT,
            beam_size=1,
        )
        texts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        transcript = " ".join(texts).strip()
        latency_ms = int((time.perf_counter() - t0) * 1000)
        detected_lang = getattr(info, "language", None) or (lang_arg or "hi")
        lang_prob = float(getattr(info, "language_probability", 0.0) or 0.0)
        info_dur_ms = int(float(getattr(info, "duration", 0.0) or 0.0) * 1000)

        return SpeechTranscriptionResult(
            transcript=transcript,
            language=detected_lang,
            confidence=round(lang_prob * 100.0, 2) if transcript else 0.0,
            vad_speech_ratio=speech_ratio,
            duration_ms=duration_ms or info_dur_ms,
            engine_latency_ms=latency_ms,
            provider=f"faster-whisper-{self.model_size}",
            no_speech=(len(transcript) == 0),
            retention_deleted=True,
        )


_active_provider: Optional[SpeechProvider] = None


def set_speech_provider_for_tests(provider: Optional[SpeechProvider]) -> None:
    global _active_provider
    _active_provider = provider


def get_speech_provider() -> SpeechProvider:
    if _active_provider is not None:
        return _active_provider
    return FasterWhisperSpeechProvider()


def transcribe_uploaded_audio(
    content: bytes,
    filename: str,
    language_hint: Optional[str] = None,
    provider: Optional[SpeechProvider] = None,
) -> SpeechTranscriptionResult:
    if not content:
        raise ValueError("Uploaded audio payload is empty.")
    if len(content) > settings.MAX_AUDIO_UPLOAD_BYTES:
        raise ValueError(f"Audio file exceeds max allowed size ({settings.MAX_AUDIO_UPLOAD_BYTES} bytes).")

    ext = Path(filename or "audio.wav").suffix.lower() or ".wav"
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise ValueError(f"Unsupported audio format '{ext}'. Allowed: {sorted(ALLOWED_AUDIO_EXTENSIONS)}")

    engine_provider = provider or get_speech_provider()
    temp_file_path: Optional[Path] = None

    with tempfile.TemporaryDirectory(prefix="mf_stt_") as tmpdir:
        temp_file_path = Path(tmpdir) / f"upload{ext}"
        temp_file_path.write_bytes(content)
        result = engine_provider.transcribe_file(temp_file_path, language_hint=language_hint)
        if settings.AUDIO_RETENTION_SECONDS == 0 and temp_file_path.exists():
            temp_file_path.unlink()
            result.retention_deleted = True

    return result
