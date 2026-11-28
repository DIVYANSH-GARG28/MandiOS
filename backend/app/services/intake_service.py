import hashlib
import hmac
import json
import re
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import AuditLog, IntakeEvent
from app.schemas.schemas import VoiceProcessRequest, VoiceProcessResponse
from app.services.speech_service import transcribe_uploaded_audio
from app.services.voice_service import VoiceService

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
LOW_OCR_CONFIDENCE_THRESHOLD = 0.78


class DuplicateIntakeError(ValueError):
    """Raised when an external message ID has already been ingested for this distributor."""


def clean_whatsapp_multiline_text(raw_text: str) -> str:
    """Normalize forwarded/bulleted WhatsApp order lists while preserving item separation."""
    cleaned_lines: List[str] = []
    for line in raw_text.splitlines():
        s = line.strip()
        if not s:
            continue
        # Strip leading list markers ('-', '*', '•', '1.', '2)') and forwarding labels
        s = re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", s)
        s = re.sub(r"^forwarded\s*:?\s*", "", s, flags=re.IGNORECASE)
        if s:
            cleaned_lines.append(s)
    return "\n".join(cleaned_lines)


def normalize_ocr_line(text: str) -> str:
    """Fix common OCR spacing merges like 'CartonHavells' or '36WBatten' without breaking SKUs."""
    s = text.strip()
    if "-" in s and s.upper() == s:
        return s
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = re.sub(r"(\d+[wW])([A-Za-z])", r"\1 \2", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


class _RapidOcrEngine:
    _instance = None

    @classmethod
    def get_engine(cls):
        if cls._instance is None:
            from rapidocr_onnxruntime import RapidOCR

            cls._instance = RapidOCR()
        return cls._instance

    def extract_lines(self, image_path: Path) -> List[Tuple[str, float]]:
        ocr = self.get_engine()
        result, _ = ocr(str(image_path))
        lines: List[Tuple[str, float]] = []
        for entry in result or []:
            text = normalize_ocr_line(str(entry[1]))
            conf = float(entry[2])
            if text:
                lines.append((text, conf))
        return lines


_ocr_override = None


def set_ocr_provider_for_tests(provider) -> None:
    global _ocr_override
    _ocr_override = provider


def extract_slip_ocr(content: bytes, filename: str) -> Dict[str, Any]:
    """Validate uploaded slip image, run local OCR inside an ephemeral directory, and flag low-confidence fields."""
    if not content:
        raise ValueError("Uploaded slip image is empty.")
    if len(content) > settings.MAX_IMAGE_UPLOAD_BYTES:
        raise ValueError(f"Slip image exceeds max size ({settings.MAX_IMAGE_UPLOAD_BYTES} bytes).")

    ext = Path(filename or "slip.png").suffix.lower() or ".png"
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_IMAGE_EXTENSIONS)}")

    with tempfile.TemporaryDirectory(prefix="mf_ocr_") as tmpdir:
        img_path = Path(tmpdir) / f"slip{ext}"
        img_path.write_bytes(content)
        try:
            with Image.open(img_path) as im:
                im.verify()
        except (UnidentifiedImageError, Exception) as exc:
            raise ValueError("Uploaded file is not a valid readable image.") from exc

        engine = _ocr_override if _ocr_override is not None else _RapidOcrEngine()
        raw_lines = engine.extract_lines(img_path)
        if img_path.exists():
            img_path.unlink()

    if not raw_lines:
        return {
            "extracted_text": "",
            "lines": [],
            "mean_confidence": 0.0,
            "uncertain_fields": [{"reason": "NO_TEXT_DETECTED", "detail": "Slip image unreadable; manual typing recommended."}],
        }

    uncertain_fields: List[Dict[str, Any]] = []
    structured_lines: List[Dict[str, Any]] = []
    for idx, (text, conf) in enumerate(raw_lines):
        low = conf < LOW_OCR_CONFIDENCE_THRESHOLD
        structured_lines.append({"line": idx + 1, "text": text, "confidence": round(conf, 3), "uncertain": low})
        if low:
            uncertain_fields.append(
                {
                    "line": idx + 1,
                    "text": text,
                    "confidence": round(conf, 3),
                    "reason": "LOW_OCR_CONFIDENCE",
                }
            )

    mean_conf = sum(c for _, c in raw_lines) / len(raw_lines)
    return {
        "extracted_text": "\n".join(t for t, _ in raw_lines),
        "lines": structured_lines,
        "mean_confidence": round(mean_conf * 100.0, 2),
        "uncertain_fields": uncertain_fields,
    }


def verify_whatsapp_signature(raw_body: bytes, signature_header: Optional[str], app_secret: str) -> bool:
    """Verify Meta/WhatsApp Cloud API X-Hub-Signature-256 HMAC-SHA256 header."""
    if not signature_header or not signature_header.startswith("sha256=") or not app_secret:
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


class IntakeService:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id
        self.voice_service = VoiceService(db, distributor_id=distributor_id)

    def _check_duplicate_message(self, external_message_id: Optional[str]) -> None:
        if not external_message_id:
            return
        exists = (
            self.db.query(IntakeEvent.id)
            .filter(
                IntakeEvent.distributor_id == self.distributor_id,
                IntakeEvent.external_message_id == external_message_id,
            )
            .first()
        )
        if exists:
            raise DuplicateIntakeError(f"Duplicate intake message ID '{external_message_id}' ignored.")

    def _record_event(
        self,
        channel: str,
        extracted_text: str,
        user_id: Optional[int],
        raw_payload_text: Optional[str] = None,
        external_message_id: Optional[str] = None,
        sender_ref: Optional[str] = None,
        confidence: Optional[float] = None,
        uncertain_fields: Optional[List[Dict[str, Any]]] = None,
        draft_id: Optional[str] = None,
        processing_state: str = "DRAFT_CREATED",
    ) -> IntakeEvent:
        evt = IntakeEvent(
            id=str(uuid.uuid4()),
            distributor_id=self.distributor_id,
            user_id=user_id,
            channel=channel,
            external_message_id=external_message_id,
            sender_ref=sender_ref,
            raw_payload_text=raw_payload_text,
            extracted_text=extracted_text,
            confidence=Decimal(str(round(confidence, 2))) if confidence is not None else None,
            uncertain_fields_json=json.dumps(uncertain_fields) if uncertain_fields else None,
            processing_state=processing_state,
            draft_id=draft_id,
        )
        self.db.add(evt)
        self.db.add(
            AuditLog(
                distributor_id=self.distributor_id,
                entity_type="INTAKE",
                action=f"INTAKE_{channel}",
                user_id=user_id,
                details=f"Channel {channel} processed ({processing_state}), draft={draft_id or 'none'}",
            )
        )
        self.db.commit()
        self.db.refresh(evt)
        return evt

    def ingest_whatsapp_text(
        self,
        text: str,
        user_id: int,
        external_message_id: Optional[str] = None,
        sender_ref: Optional[str] = None,
        selected_warehouse_id: Optional[int] = None,
        draft_id: Optional[str] = None,
        channel: str = "WHATSAPP_TEXT",
    ) -> Dict[str, Any]:
        self._check_duplicate_message(external_message_id)
        cleaned = clean_whatsapp_multiline_text(text)
        if not cleaned:
            raise ValueError("WhatsApp message contains no order text.")

        voice_res = self.voice_service.process_voice_turn(
            VoiceProcessRequest(
                text=cleaned,
                user_id=user_id,
                draft_id=draft_id,
                selected_warehouse_id=selected_warehouse_id,
            )
        )
        state = "FAILED" if voice_res.step == "FAILED" else "DRAFT_CREATED"
        evt = self._record_event(
            channel=channel,
            extracted_text=cleaned,
            raw_payload_text=text,
            user_id=user_id,
            external_message_id=external_message_id,
            sender_ref=sender_ref,
            draft_id=voice_res.draft.draft_id,
            processing_state=state,
        )
        return {"intake_event_id": evt.id, "channel": channel, "voice_response": voice_res}

    def ingest_voice_note(
        self,
        audio_bytes: bytes,
        filename: str,
        user_id: int,
        language: Optional[str] = "auto",
        external_message_id: Optional[str] = None,
        selected_warehouse_id: Optional[int] = None,
        draft_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._check_duplicate_message(external_message_id)
        stt = transcribe_uploaded_audio(audio_bytes, filename, language_hint=language)
        if stt.no_speech or not stt.transcript.strip():
            evt = self._record_event(
                channel="WHATSAPP_VOICE_NOTE",
                extracted_text="",
                user_id=user_id,
                external_message_id=external_message_id,
                confidence=0.0,
                uncertain_fields=[{"reason": "NO_SPEECH_DETECTED"}],
                processing_state="FAILED",
            )
            return {
                "intake_event_id": evt.id,
                "channel": "WHATSAPP_VOICE_NOTE",
                "stt": stt.model_dump(),
                "voice_response": VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Voice note mein clear speech nahi mili. Dobara record karein ya type karein.",
                    transcript="",
                    normalized_text="",
                    intent="UNCLEAR",
                    draft=self.voice_service.process_voice_turn(VoiceProcessRequest(text=".", user_id=user_id)).draft,
                ),
            }

        voice_res = self.voice_service.process_voice_turn(
            VoiceProcessRequest(
                text=stt.transcript,
                user_id=user_id,
                draft_id=draft_id,
                selected_warehouse_id=selected_warehouse_id,
            )
        )
        evt = self._record_event(
            channel="WHATSAPP_VOICE_NOTE",
            extracted_text=stt.transcript,
            user_id=user_id,
            external_message_id=external_message_id,
            confidence=stt.confidence,
            draft_id=voice_res.draft.draft_id,
            processing_state="FAILED" if voice_res.step == "FAILED" else "DRAFT_CREATED",
        )
        return {
            "intake_event_id": evt.id,
            "channel": "WHATSAPP_VOICE_NOTE",
            "stt": stt.model_dump(),
            "voice_response": voice_res,
        }

    def ingest_slip_image(
        self,
        image_bytes: bytes,
        filename: str,
        user_id: int,
        external_message_id: Optional[str] = None,
        selected_warehouse_id: Optional[int] = None,
        draft_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._check_duplicate_message(external_message_id)
        ocr_res = extract_slip_ocr(image_bytes, filename)
        extracted_text = ocr_res["extracted_text"]
        if not extracted_text:
            evt = self._record_event(
                channel="SLIP_OCR",
                extracted_text="",
                user_id=user_id,
                external_message_id=external_message_id,
                confidence=0.0,
                uncertain_fields=ocr_res["uncertain_fields"],
                processing_state="FAILED",
            )
            raise ValueError("Slip image unreadable: no text detected.")

        voice_res = self.voice_service.process_voice_turn(
            VoiceProcessRequest(
                text=extracted_text,
                user_id=user_id,
                draft_id=draft_id,
                selected_warehouse_id=selected_warehouse_id,
            )
        )
        evt = self._record_event(
            channel="SLIP_OCR",
            extracted_text=extracted_text,
            user_id=user_id,
            external_message_id=external_message_id,
            confidence=ocr_res["mean_confidence"],
            uncertain_fields=ocr_res["uncertain_fields"],
            draft_id=voice_res.draft.draft_id,
            processing_state="FAILED" if voice_res.step == "FAILED" else "DRAFT_CREATED",
        )
        return {
            "intake_event_id": evt.id,
            "channel": "SLIP_OCR",
            "ocr": ocr_res,
            "voice_response": voice_res,
        }
