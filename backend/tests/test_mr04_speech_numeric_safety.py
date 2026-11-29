import io
import math
import struct
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.seed_data import seed_database
from app.services.nlp_parser import parse_quantity_and_unit
from app.services.speech_service import (
    SpeechProvider,
    SpeechTranscriptionResult,
    evaluate_speech_numeric_safety,
    set_speech_provider_for_tests,
)
from tests.conftest import login_headers

client = TestClient(app)


def _tone_wav_bytes(amplitude: int = 8000, duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    n_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        samples = bytearray()
        for i in range(n_frames):
            val = int(amplitude * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            samples.extend(struct.pack("<h", val))
        wf.writeframes(bytes(samples))
    return buf.getvalue()


class _FixedTranscriptProvider(SpeechProvider):
    def __init__(self, transcript: str, *, confidence: float = 92.0, language: str = "hi", avg_logprob: float = -0.2):
        self.transcript = transcript
        self.confidence = confidence
        self.language = language
        self.avg_logprob = avg_logprob

    def transcribe_file(self, audio_path: Path, language_hint=None) -> SpeechTranscriptionResult:
        return SpeechTranscriptionResult(
            transcript=self.transcript,
            language=self.language,
            confidence=self.confidence,
            vad_speech_ratio=0.85,
            duration_ms=500,
            engine_latency_ms=42,
            provider="mock-whisper-base",
            no_speech=False,
            retention_deleted=True,
            avg_logprob=self.avg_logprob,
        )


def test_mr04_default_whisper_model_is_base():
    assert settings.WHISPER_MODEL_SIZE == "base"


def test_mr04_nlp_digit_word_separation_and_asr_homophones():
    q1, u1, _ = parse_quantity_and_unit("Send 120Syska 12W batten from Bhagirath")
    assert q1 == 120
    assert u1 == "PCS"

    q2, u2, _ = parse_quantity_and_unit("10Kartons Syska 12W Cool White")
    assert q2 == 10
    assert u2 == "CARTON"

    q3, _, _ = parse_quantity_and_unit("Pachhatar piece Crompton 20W batten")
    assert q3 == 75

    q4, _, _ = parse_quantity_and_unit("Order SO-2026-00001 status Philips 18W")
    assert q4 is None


def test_mr04_numeric_safety_flags_hallucinations_conflicts_and_low_confidence():
    # Normal confident utterance should NOT demand confirmation
    nums_ok, flag_ok, reasons_ok = evaluate_speech_numeric_safety(
        "Sharma Traders ke liye 50 Philips 18 watt cool white panels",
        confidence=93.5,
        avg_logprob=-0.22,
        language="hi",
    )
    assert nums_ok == ["50"]
    assert flag_ok is False
    assert reasons_ok == []

    # Hallucinated spike (50 -> 450)
    _, flag_spike, reasons_spike = evaluate_speech_numeric_safety(
        "Sharma Traders ke liye 450 Philips 18 watt panels",
        confidence=88.0,
        avg_logprob=-0.30,
        language="en",
    )
    assert flag_spike is True
    assert any("450" in r for r in reasons_spike)

    # Dropped "nahi" leaving conflicting numbers ("50, 15")
    _, flag_conflict, reasons_conflict = evaluate_speech_numeric_safety(
        "50, 15 pieces",
        confidence=97.0,
        avg_logprob=-0.25,
        language="hi",
    )
    assert flag_conflict is True
    assert any("distinct numbers" in r.lower() for r in reasons_conflict)

    # Merged ASR token ("A50", "K5", "10Kt") + non-hi/en detected script ("ur")
    _, flag_merge, reasons_merge = evaluate_speech_numeric_safety(
        "Sharma Traders Gelea A50 Philips 18W",
        confidence=50.1,
        avg_logprob=-0.95,
        language="ur",
    )
    assert flag_merge is True
    assert len(reasons_merge) >= 3

    _, flag_kt, reasons_kt = evaluate_speech_numeric_safety(
        "10Kt Syska 12W Cool White",
        confidence=86.5,
        avg_logprob=-0.45,
        language="hi",
    )
    assert flag_kt is True
    assert any("10kt" in r.lower() for r in reasons_kt)


def test_mr04_transcribe_endpoint_propagates_numeric_review_flags():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")
    wav_bytes = _tone_wav_bytes()

    set_speech_provider_for_tests(
        _FixedTranscriptProvider("50, 15 pieces", confidence=95.0, language="hi", avg_logprob=-0.25)
    )
    try:
        res_flag = client.post(
            "/api/v1/voice/transcribe",
            headers=op_headers,
            files={"file": ("conflict.wav", wav_bytes, "audio/wav")},
        )
        assert res_flag.status_code == 200, res_flag.text
        body = res_flag.json()
        assert body["requires_numeric_confirmation"] is True
        assert body["detected_numbers"] == ["50", "15"]
        assert len(body["uncertainty_reasons"]) >= 1

        set_speech_provider_for_tests(
            _FixedTranscriptProvider("50 Philips 18W cool white panels", confidence=94.0, language="en", avg_logprob=-0.18)
        )
        res_clean = client.post(
            "/api/v1/voice/transcribe",
            headers=op_headers,
            files={"file": ("clean.wav", wav_bytes, "audio/wav")},
        )
        assert res_clean.status_code == 200
        assert res_clean.json()["requires_numeric_confirmation"] is False
        assert res_clean.json()["detected_numbers"] == ["50"]
    finally:
        set_speech_provider_for_tests(None)
