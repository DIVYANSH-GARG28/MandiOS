import array
import os
import queue
import re
import tempfile
import threading
import time
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.nlp_parser import (
    extract_brand,
    extract_category,
    extract_intent,
    extract_wattage,
    normalize_text,
    parse_quantity_and_unit,
)

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".mp4", ".aac"}
DOMAIN_INITIAL_PROMPT = (
    "Electrical wholesale order: Philips, Havells, Syska, Crompton, Wipro, Orient, Polycab, Bajaj, Luminous, "
    "18W LED Panel, 36W Batten, 15W, 12W, 20W, Cool White, Warm White, carton, pieces, nag."
)
_WHISPER_SEMAPHORE = threading.BoundedSemaphore(max(1, int(getattr(settings, "AI_MAX_CONCURRENT_JOBS", 2))))
_NON_HI_EN_SCRIPT_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u0980-\u0dff]")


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
    avg_logprob: Optional[float] = None
    detected_numbers: List[str] = Field(default_factory=list)
    requires_numeric_confirmation: bool = False
    uncertainty_reasons: List[str] = Field(default_factory=list)


def evaluate_speech_numeric_safety(
    transcript: str,
    *,
    confidence: float,
    avg_logprob: Optional[float] = None,
    language: str = "hi",
) -> Tuple[List[str], bool, List[str]]:
    """Inspect ASR transcript and acoustic confidence for ambiguous/hallucinated quantities."""
    txt = (transcript or "").strip()
    if not txt:
        return [], False, []

    low = txt.lower()
    stripped = re.sub(r"\bso-\d{4}-\d+\b", " ", low)
    stripped = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:wattages?|watts?|w|wat|vat|vaat|vaatkul|vatkul|vaath|vath|waat|wad|ward|k|mm|ft|feet|inch|mtr|meter)\b",
        " ",
        stripped,
    )
    stripped = re.sub(r"\b(?:sector|sec|line|item)\s*\d+\b", " ", stripped)

    detected_numbers = re.findall(r"\b\d+(?:\.\d+)?\b", stripped)
    reasons: List[str] = []

    if confidence > 0.0 and confidence < 70.0:
        reasons.append(f"Low speech language confidence ({confidence:.1f}%).")
    if avg_logprob is not None and avg_logprob < -0.75:
        reasons.append(f"Low acoustic segment confidence (logprob {avg_logprob:.2f}).")
    if language and language.split("-")[0].lower() not in ("hi", "en"):
        reasons.append(f"Detected non-Hindi/English script language '{language}'; verify transcript.")
    if _NON_HI_EN_SCRIPT_RE.search(txt):
        reasons.append("Unexpected non-Hindi/English script detected in transcript; verify quantity manually.")

    # Catch ASR merges like "A50", "K5", "Co73", or "10Kt" where words & digits fused
    merged_prefix = re.findall(r"\b([a-z]{1,2}\d+)\b", stripped)
    suspicious_prefix = [tok for tok in merged_prefix if not re.match(r"^[tw][58]$", tok)]
    merged_suffix = re.findall(
        r"\b(\d+(?!(?:w|watt|watts|k|mm|ft|pcs|pc|st|nd|rd|th)\b)[a-z]{1,3})\b",
        stripped,
    )
    suspicious_merges = suspicious_prefix + merged_suffix
    if suspicious_merges:
        reasons.append(f"Ambiguous alphanumeric token(s) {', '.join(suspicious_merges)}; confirm heard quantity.")

    # Catch multiple wattage tokens in a single item clause (e.g. "19W Wipro 15W" or "64W, 36W" quantity confusion)
    for raw_clause in re.split(r"\b(?:aur|plus|tatha|&)\b|[\n;]", low):
        clause_watts = re.findall(r"\b\d+(?:\.\d+)?\s*(?:wattages?|watts?|w|wat|vat|vaat|vaatkul|vath|waat|wad|ward)\b", raw_clause)
        if len(clause_watts) >= 2:
            reasons.append(
                f"Multiple wattage tokens ({', '.join(clause_watts)}) in one clause; confirm ordered quantity vs wattage."
            )
            break

    # Catch conflicting numbers inside the same comma/clause segment when "nahi" is omitted (e.g. "50, 15")
    for raw_clause in re.split(r"\b(?:aur|plus|tatha|&)\b|[\n;]", stripped):
        clause_nums = re.findall(r"\b\d+(?:\.\d+)?\b", raw_clause)
        if len(set(clause_nums)) >= 2 and "nahi" not in raw_clause:
            reasons.append(f"Multiple distinct numbers ({', '.join(clause_nums)}) in one item; confirm exact quantity.")
            break

    # Catch Hindi imperative "do" ("give") misheard as trailing bare numeral "2"
    if re.search(r"\b2\s*[.!?]*$", low) and not re.search(r"\b2\s+(?:piece|pieces|pcs|nag|carton|cartons|peti|box)\b", low):
        reasons.append("Trailing '2' detected (possible Hindi 'do'/'give' confusion); verify quantity.")

    # Catch order transcripts where quantity was erased or garbled by ASR
    norm_txt = normalize_text(txt)
    parsed_qty, _, _ = parse_quantity_and_unit(norm_txt)
    intent = extract_intent(txt)
    has_product_cue = bool(extract_brand(norm_txt) or extract_wattage(norm_txt) or extract_category(norm_txt))
    if intent in ("CREATE_ORDER", "ADD_ITEM", "CORRECTION") and parsed_qty is None and (has_product_cue or not detected_numbers):
        reasons.append("No unambiguous order quantity detected in speech transcript; enter/verify quantity manually.")

    # Flag implausibly large single-line wholesale PCS/carton spikes (e.g. "50" misheard as "450")
    large_nums = [n for n in detected_numbers if float(n) >= 400]
    if large_nums:
        reasons.append(f"High numeric quantity detected ({', '.join(large_nums)}); confirm before executing.")

    return detected_numbers, len(reasons) > 0, reasons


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
            workers = max(1, int(getattr(settings, "AI_MAX_CONCURRENT_JOBS", 2)))
            self._model_cache[key] = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=2,
                num_workers=workers,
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
        with _WHISPER_SEMAPHORE:
            segments, info = model.transcribe(
                audio_pcm,
                language=lang_arg,
                vad_filter=True,
                initial_prompt=DOMAIN_INITIAL_PROMPT,
                beam_size=3,
                temperature=0.0,
                condition_on_previous_text=False,
                no_repeat_ngram_size=3,
                repetition_penalty=1.15,
            )
            seg_list = list(segments)
        texts = [seg.text.strip() for seg in seg_list if seg.text and seg.text.strip()]
        transcript = " ".join(texts).strip()
        logprobs = [float(seg.avg_logprob) for seg in seg_list if getattr(seg, "avg_logprob", None) is not None]
        mean_logprob = round(sum(logprobs) / len(logprobs), 3) if logprobs else None
        latency_ms = int((time.perf_counter() - t0) * 1000)
        detected_lang = getattr(info, "language", None) or (lang_arg or "hi")
        lang_prob = float(getattr(info, "language_probability", 0.0) or 0.0)
        info_dur_ms = int(float(getattr(info, "duration", 0.0) or 0.0) * 1000)
        conf_pct = round(lang_prob * 100.0, 2) if transcript else 0.0
        det_nums, needs_confirm, reasons = evaluate_speech_numeric_safety(
            transcript,
            confidence=conf_pct,
            avg_logprob=mean_logprob,
            language=detected_lang,
        )

        return SpeechTranscriptionResult(
            transcript=transcript,
            language=detected_lang,
            confidence=conf_pct,
            vad_speech_ratio=speech_ratio,
            duration_ms=duration_ms or info_dur_ms,
            engine_latency_ms=latency_ms,
            provider=f"faster-whisper-{self.model_size}",
            no_speech=(len(transcript) == 0),
            retention_deleted=True,
            avg_logprob=mean_logprob,
            detected_numbers=det_nums,
            requires_numeric_confirmation=needs_confirm,
            uncertainty_reasons=reasons,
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
        if not result.no_speech and result.transcript.strip() and not result.uncertainty_reasons:
            det_nums, needs_confirm, reasons = evaluate_speech_numeric_safety(
                result.transcript,
                confidence=result.confidence,
                avg_logprob=result.avg_logprob,
                language=result.language,
            )
            result.detected_numbers = det_nums
            result.requires_numeric_confirmation = needs_confirm
            result.uncertainty_reasons = reasons
        if settings.AUDIO_RETENTION_SECONDS == 0 and temp_file_path.exists():
            temp_file_path.unlink()
            result.retention_deleted = True

    return result
