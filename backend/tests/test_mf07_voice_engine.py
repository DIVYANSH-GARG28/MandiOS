import io
import math
import struct
import tempfile
import wave
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.seed_data import seed_database
from app.services.speech_service import (
    SpeechProvider,
    SpeechTranscriptionResult,
    analyze_wav_energy_vad,
    set_speech_provider_for_tests,
)
from tests.conftest import login_headers

client = TestClient(app)


def _make_wav_bytes(amplitude: int = 0, duration_sec: float = 0.6, sample_rate: int = 16000) -> bytes:
    n_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        if amplitude == 0:
            wf.writeframes(b"\x00\x00" * n_frames)
        else:
            samples = bytearray()
            for i in range(n_frames):
                val = int(amplitude * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
                samples.extend(struct.pack("<h", val))
            wf.writeframes(bytes(samples))
    return buf.getvalue()


class _FakeLocalWhisperProvider(SpeechProvider):
    def __init__(self, transcript_text: str):
        self.transcript_text = transcript_text
        self.seen_paths: list[Path] = []

    def transcribe_file(self, audio_path: Path, language_hint=None) -> SpeechTranscriptionResult:
        self.seen_paths.append(audio_path)
        ratio, dur_ms, _ = analyze_wav_energy_vad(audio_path)
        if ratio == 0.0:
            return SpeechTranscriptionResult(
                transcript="",
                language=language_hint or "hi",
                confidence=0.0,
                vad_speech_ratio=0.0,
                duration_ms=dur_ms,
                engine_latency_ms=4,
                provider="faster-whisper-tiny",
                no_speech=True,
                retention_deleted=True,
            )
        return SpeechTranscriptionResult(
            transcript=self.transcript_text,
            language="hi",
            confidence=94.5,
            vad_speech_ratio=ratio,
            duration_ms=dur_ms,
            engine_latency_ms=180,
            provider="faster-whisper-tiny",
            no_speech=False,
            retention_deleted=True,
        )


def test_vad_filters_silence_and_retention_cleanup():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")
    fake = _FakeLocalWhisperProvider("Sharma Traders ke liye 50 Philips 18 watt cool white panels")
    set_speech_provider_for_tests(fake)
    try:
        # 1. Silent WAV -> VAD short-circuits with no_speech=True and deletes temp upload
        silent_wav = _make_wav_bytes(amplitude=0, duration_sec=0.5)
        r_silent = client.post(
            "/api/v1/voice/transcribe",
            headers=op_headers,
            files={"file": ("silence.wav", silent_wav, "audio/wav")},
        )
        assert r_silent.status_code == 200, r_silent.text
        data_s = r_silent.json()
        assert data_s["no_speech"] is True
        assert data_s["transcript"] == ""
        assert data_s["vad_speech_ratio"] == 0.0
        assert data_s["retention_deleted"] is True
        assert fake.seen_paths and not fake.seen_paths[-1].exists()

        # 2. Active speech WAV -> transcribes cleanly and deletes temp audio immediately
        speech_wav = _make_wav_bytes(amplitude=8000, duration_sec=0.5)
        r_ok = client.post(
            "/api/v1/voice/transcribe",
            headers=op_headers,
            files={"file": ("order.wav", speech_wav, "audio/wav")},
        )
        assert r_ok.status_code == 200, r_ok.text
        data_ok = r_ok.json()
        assert data_ok["no_speech"] is False
        assert "Sharma Traders" in data_ok["transcript"]
        assert data_ok["vad_speech_ratio"] > 0.5
        assert data_ok["retention_deleted"] is True
        assert not fake.seen_paths[-1].exists()

        # Transcription alone MUST NOT create any sales order
        orders_after = client.get("/api/v1/orders", headers=op_headers).json()
        assert all("order.wav" not in (o.get("voice_transcript") or "") for o in orders_after)
    finally:
        set_speech_provider_for_tests(None)


def test_transcribe_auth_and_validation_guards():
    seed_database()
    acc_headers = login_headers(client, "accountant", "5678")
    op_headers = login_headers(client, "operator", "1234")
    speech_wav = _make_wav_bytes(amplitude=5000, duration_sec=0.3)

    # Unauthenticated -> 401
    assert client.post("/api/v1/voice/transcribe", files={"file": ("a.wav", speech_wav, "audio/wav")}).status_code == 401
    # Accountant -> 403
    assert client.post("/api/v1/voice/transcribe", headers=acc_headers, files={"file": ("a.wav", speech_wav, "audio/wav")}).status_code == 403
    # Bad extension -> 400
    assert client.post("/api/v1/voice/transcribe", headers=op_headers, files={"file": ("bad.exe", b"MZ", "application/octet-stream")}).status_code == 400
    # Empty payload -> 400
    assert client.post("/api/v1/voice/transcribe", headers=op_headers, files={"file": ("empty.wav", b"", "audio/wav")}).status_code == 400
