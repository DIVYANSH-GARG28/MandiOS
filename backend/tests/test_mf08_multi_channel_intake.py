import hashlib
import hmac
import io
import json
import math
import struct
import wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.seed_data import seed_database
from app.services.intake_service import set_ocr_provider_for_tests
from app.services.speech_service import SpeechProvider, SpeechTranscriptionResult, set_speech_provider_for_tests
from tests.conftest import login_headers

client = TestClient(app)


def _make_tone_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        frames = bytearray()
        for i in range(8000):
            frames.extend(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000))))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _make_slip_png() -> bytes:
    img = Image.new("RGB", (900, 260), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    except Exception:
        font = ImageFont.load_default()
    draw.text((25, 25), "Sharma Traders", fill="black", font=font)
    draw.text((25, 85), "10 Philips 18W Cool White Panel", fill="black", font=font)
    draw.text((25, 145), "15 Havells 36W Batten", fill="black", font=font)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class _FixedSpeech(SpeechProvider):
    def transcribe_file(self, audio_path: Path, language_hint=None) -> SpeechTranscriptionResult:
        return SpeechTranscriptionResult(
            transcript="Sharma Traders ke liye 10 Philips 18 watt cool white panels",
            language="hi",
            confidence=93.0,
            vad_speech_ratio=0.9,
            duration_ms=500,
            engine_latency_ms=80,
            provider="faster-whisper-tiny",
            no_speech=False,
            retention_deleted=True,
        )


class _LowConfOcr:
    def extract_lines(self, image_path: Path):
        return [
            ("Sharma Traders", 0.92),
            ("10 Philips 18W Cool White Panel", 0.61),  # Below 0.78 -> flagged uncertain
        ]


def test_whatsapp_multiline_dedup_and_unified_pipeline():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    msg = "Sharma Traders\n- 10 Philips 18W Cool White Panel\n- 15 Havells 36W Batten\nBawana godown"
    r1 = client.post(
        "/api/v1/intake/whatsapp-text",
        headers=op_headers,
        json={"text": msg, "external_message_id": "wamid.mf08.001", "sender_ref": "+919810111223"},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["channel"] == "WHATSAPP_TEXT"
    vr = d1["voice_response"]
    assert vr["step"] == "VALIDATED"
    assert len(vr["draft"]["items"]) == 2
    assert vr["draft"]["items"][0]["sku"].startswith("PHIL-18W-CW")
    assert vr["draft"]["items"][1]["sku"].startswith("HAVL-36W")

    # Duplicate message ID rejected cleanly with 409
    r_dup = client.post(
        "/api/v1/intake/whatsapp-text",
        headers=op_headers,
        json={"text": msg, "external_message_id": "wamid.mf08.001"},
    )
    assert r_dup.status_code == 409


def test_voice_note_and_slip_ocr_with_uncertainty_flags():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    # 1. Voice-note intake via speech provider
    set_speech_provider_for_tests(_FixedSpeech())
    try:
        r_vn = client.post(
            "/api/v1/intake/voice-note",
            headers=op_headers,
            files={"file": ("voice_note.wav", _make_tone_wav(), "audio/wav")},
            data={"external_message_id": "wamid.mf08.vn.001"},
        )
        assert r_vn.status_code == 200, r_vn.text
        vn = r_vn.json()
        assert vn["channel"] == "WHATSAPP_VOICE_NOTE"
        assert vn["voice_response"]["draft"]["items"][0]["sku"].startswith("PHIL-18W-CW")
    finally:
        set_speech_provider_for_tests(None)

    # 2. Real RapidOCR local slip image test
    r_ocr_real = client.post(
        "/api/v1/intake/slip-ocr",
        headers=op_headers,
        files={"file": ("slip.png", _make_slip_png(), "image/png")},
        data={"external_message_id": "wamid.mf08.ocr.real"},
    )
    assert r_ocr_real.status_code == 200, r_ocr_real.text
    real_data = r_ocr_real.json()
    assert real_data["channel"] == "SLIP_OCR"
    assert "Sharma Traders" in real_data["ocr"]["extracted_text"]
    assert len(real_data["voice_response"]["draft"]["items"]) == 2

    # 3. Low-confidence line flags uncertain_fields cleanly
    set_ocr_provider_for_tests(_LowConfOcr())
    try:
        r_low = client.post(
            "/api/v1/intake/slip-ocr",
            headers=op_headers,
            files={"file": ("lowconf.png", _make_slip_png(), "image/png")},
            data={"external_message_id": "wamid.mf08.ocr.low"},
        )
        assert r_low.status_code == 200, r_low.text
        low_data = r_low.json()
        assert len(low_data["ocr"]["uncertain_fields"]) == 1
        assert low_data["ocr"]["uncertain_fields"][0]["reason"] == "LOW_OCR_CONFIDENCE"
    finally:
        set_ocr_provider_for_tests(None)

    # 4. Invalid uploads rejected with 400
    assert client.post(
        "/api/v1/intake/slip-ocr",
        headers=op_headers,
        files={"file": ("bad.txt", b"not an image", "text/plain")},
    ).status_code == 400
    assert client.post(
        "/api/v1/intake/slip-ocr",
        headers=op_headers,
        files={"file": ("corrupt.png", b"corrupt bytes", "image/png")},
    ).status_code == 400


def test_whatsapp_webhook_security_disabled_by_default_and_hmac_verified():
    seed_database()

    # Unconfigured webhook returns 503 BLOCKED_EXTERNAL
    assert client.get("/api/v1/intake/whatsapp/webhook").status_code == 503
    assert client.post("/api/v1/intake/whatsapp/webhook", json={}).status_code == 503

    orig_enabled = settings.WHATSAPP_WEBHOOK_ENABLED
    orig_secret = settings.WHATSAPP_APP_SECRET
    orig_verify = settings.WHATSAPP_VERIFY_TOKEN
    try:
        settings.WHATSAPP_WEBHOOK_ENABLED = True
        settings.WHATSAPP_APP_SECRET = "test_whatsapp_hmac_secret"
        settings.WHATSAPP_VERIFY_TOKEN = "verify_tok_123"

        # Challenge handshake
        r_chal = client.get(
            "/api/v1/intake/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "verify_tok_123", "hub.challenge": "998877"},
        )
        assert r_chal.status_code == 200 and r_chal.text == "998877"

        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "messages": [{
                            "id": "wamid.hook.101",
                            "from": "919810111223",
                            "text": {"body": "Sharma Traders ke liye 10 Philips 18W cool white panel"},
                        }]
                    }
                }]
            }]
        }
        raw = json.dumps(payload).encode("utf-8")

        # Invalid signature -> 401
        assert client.post(
            "/api/v1/intake/whatsapp/webhook",
            content=raw,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=deadbeef"},
        ).status_code == 401

        # Valid HMAC signature -> ingests draft and deduplicates replay
        sig = "sha256=" + hmac.new(b"test_whatsapp_hmac_secret", raw, hashlib.sha256).hexdigest()
        r_ok = client.post(
            "/api/v1/intake/whatsapp/webhook",
            content=raw,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["processed"][0]["draft_id"] is not None

        r_replay = client.post(
            "/api/v1/intake/whatsapp/webhook",
            content=raw,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["processed"][0]["duplicate"] is True
    finally:
        settings.WHATSAPP_WEBHOOK_ENABLED = orig_enabled
        settings.WHATSAPP_APP_SECRET = orig_secret
        settings.WHATSAPP_VERIFY_TOKEN = orig_verify
