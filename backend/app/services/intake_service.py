import hashlib
import hmac
import json
import queue
import re
import tempfile
import threading
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import AuditLog, IntakeEvent
from app.schemas.schemas import VoiceProcessRequest, VoiceProcessResponse
from app.services.nlp_parser import extract_brand, extract_category, extract_wattage, parse_quantity_and_unit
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
    """Fix common OCR spacing merges like '40Havells', '25Philips18WPanel' without breaking SKUs."""
    s = re.sub(r"^[-*•]+\s*", "", text.strip())
    if not s:
        return ""

    out_tokens: List[str] = []
    for tok in s.split():
        # Preserve canonical hyphenated SKUs/IDs like PHIL-18W-CW-PNL or SO-2026-00001
        if "-" in tok and re.match(r"^[A-Z0-9-]+$", tok):
            out_tokens.append(tok)
            continue
        t = re.sub(r"([a-z])([A-Z])", r"\1 \2", tok)
        t = re.sub(r"([A-Z]{2,})([A-Z][a-z]+)", r"\1 \2", t)
        t = re.sub(r"(\d+[wW])([A-Za-z])", r"\1 \2", t)
        t = re.sub(r"(\d+)(?!(?:w|W|k|K|st|nd|rd|th)\b)([A-Za-z]{2,})", r"\1 \2", t)
        t = re.sub(r"([A-Za-z]{2,})(\d+)", r"\1 \2", t)
        out_tokens.append(t)

    return re.sub(r"\s+", " ", " ".join(out_tokens)).strip()


class _RapidOcrEngine:
    _pool_size = max(1, int(getattr(settings, "AI_MAX_CONCURRENT_JOBS", 2)))
    _pool: "queue.LifoQueue[Any]" = queue.LifoQueue(maxsize=_pool_size)
    _pool_lock = threading.Lock()
    _created_count = 0
    _semaphore = threading.BoundedSemaphore(_pool_size)

    @classmethod
    def _create_engine(cls):
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()

    @classmethod
    def acquire_engine(cls):
        try:
            return cls._pool.get_nowait()
        except queue.Empty:
            with cls._pool_lock:
                if cls._created_count < cls._pool_size:
                    cls._created_count += 1
                    return cls._create_engine()
            return cls._pool.get()

    @classmethod
    def release_engine(cls, ocr) -> None:
        try:
            cls._pool.put_nowait(ocr)
        except queue.Full:
            pass

    def extract_lines(self, image_path: Path) -> List[Tuple[str, float]]:
        target_path = image_path
        upscaled_tmp: Optional[tempfile.TemporaryDirectory] = None
        try:
            with Image.open(image_path) as im:
                im_fixed = ImageOps.exif_transpose(im)
                w, h = im_fixed.size
                if min(w, h) < 550 or im_fixed is not im:
                    upscaled_tmp = tempfile.TemporaryDirectory(prefix="mf_ocr_pre_")
                    scale = 2 if min(w, h) < 550 else 1
                    if scale > 1:
                        im_fixed = im_fixed.resize((w * scale, h * scale), Image.Resampling.LANCZOS)
                    pre_path = Path(upscaled_tmp.name) / "pre.png"
                    im_fixed.convert("RGB").save(pre_path, format="PNG")
                    target_path = pre_path
        except Exception:
            target_path = image_path

        with self._semaphore:
            ocr = self.acquire_engine()
            try:
                result, _ = ocr(str(target_path))
            finally:
                self.release_engine(ocr)
                if upscaled_tmp is not None:
                    upscaled_tmp.cleanup()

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
    normalized_pairs: List[Tuple[str, float]] = []
    for idx, (raw_text, conf) in enumerate(raw_lines):
        text = normalize_ocr_line(str(raw_text))
        if not text:
            continue
        normalized_pairs.append((text, conf))
        low = conf < LOW_OCR_CONFIDENCE_THRESHOLD
        has_product_cue = bool(extract_brand(text) or extract_category(text) or extract_wattage(text))
        qty_val, _, _ = parse_quantity_and_unit(text)
        missing_or_zero_qty = has_product_cue and (qty_val is None or qty_val <= 0)
        high_qty_spike = has_product_cue and qty_val is not None and float(qty_val) >= 400

        line_uncertain = low or missing_or_zero_qty or high_qty_spike
        structured_lines.append({"line": len(normalized_pairs), "text": text, "confidence": round(conf, 3), "uncertain": line_uncertain})
        if low:
            uncertain_fields.append(
                {
                    "line": len(normalized_pairs),
                    "text": text,
                    "confidence": round(conf, 3),
                    "reason": "LOW_OCR_CONFIDENCE",
                }
            )
        elif missing_or_zero_qty:
            uncertain_fields.append(
                {
                    "line": len(normalized_pairs),
                    "text": text,
                    "confidence": round(conf, 3),
                    "reason": "MISSING_OR_ZERO_QUANTITY",
                    "detail": f"Product line missing readable positive quantity: '{text}'.",
                }
            )
        elif high_qty_spike:
            uncertain_fields.append(
                {
                    "line": len(normalized_pairs),
                    "text": text,
                    "confidence": round(conf, 3),
                    "reason": "HIGH_QUANTITY_CHECK",
                    "detail": f"Unusually large quantity ({qty_val}) extracted; verify slip before confirmation.",
                }
            )

    if not normalized_pairs:
        return {
            "extracted_text": "",
            "lines": [],
            "mean_confidence": 0.0,
            "uncertain_fields": [{"reason": "NO_TEXT_DETECTED", "detail": "Slip image unreadable; manual typing recommended."}],
        }

    mean_conf = sum(c for _, c in normalized_pairs) / len(normalized_pairs)
    return {
        "extracted_text": "\n".join(t for t, _ in normalized_pairs),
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
        precomputed_stt=None,
    ) -> Dict[str, Any]:
        self._check_duplicate_message(external_message_id)
        stt = precomputed_stt if precomputed_stt is not None else transcribe_uploaded_audio(audio_bytes, filename, language_hint=language)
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
                audio_derived=True,
                audio_uncertain=bool(stt.requires_numeric_confirmation),
            )
        )
        uncertain = (
            [{"reason": "SPEECH_NUMERIC_REVIEW", "detail": r} for r in stt.uncertainty_reasons]
            if stt.requires_numeric_confirmation
            else None
        )
        evt = self._record_event(
            channel="WHATSAPP_VOICE_NOTE",
            extracted_text=stt.transcript,
            user_id=user_id,
            external_message_id=external_message_id,
            confidence=stt.confidence,
            uncertain_fields=uncertain,
            draft_id=voice_res.draft.draft_id,
            processing_state="FAILED" if voice_res.step == "FAILED" else ("NEEDS_REVIEW" if uncertain else "DRAFT_CREATED"),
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
        precomputed_ocr: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        self._check_duplicate_message(external_message_id)
        ocr_res = precomputed_ocr if precomputed_ocr is not None else extract_slip_ocr(image_bytes, filename)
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
        uncertain = list(ocr_res["uncertain_fields"])
        if any((it.quantity or 0) <= 0 for it in voice_res.draft.items) and not any(
            u.get("reason") in ("LOW_OCR_CONFIDENCE", "MISSING_OR_ZERO_QUANTITY") for u in uncertain
        ):
            uncertain.append(
                {
                    "reason": "MISSING_OR_ZERO_QUANTITY",
                    "detail": "One or more parsed slip items have 0 or unclear quantity; verify before confirming.",
                }
            )
        ocr_res["uncertain_fields"] = uncertain
        proc_state = "FAILED" if voice_res.step == "FAILED" else ("NEEDS_REVIEW" if uncertain else "DRAFT_CREATED")
        evt = self._record_event(
            channel="SLIP_OCR",
            extracted_text=extracted_text,
            user_id=user_id,
            external_message_id=external_message_id,
            confidence=ocr_res["mean_confidence"],
            uncertain_fields=uncertain,
            draft_id=voice_res.draft.draft_id,
            processing_state=proc_state,
        )
        return {
            "intake_event_id": evt.id,
            "channel": "SLIP_OCR",
            "ocr": ocr_res,
            "voice_response": voice_res,
        }
