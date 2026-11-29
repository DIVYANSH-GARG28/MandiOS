from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, Query, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
from app.core.security import require_roles, verify_pin
from app.models.models import ApprovalRequest, IntakeEvent, User
from app.services.ai_executor import run_cpu_inference
from app.services.intake_service import (
    DuplicateIntakeError,
    IntakeService,
    extract_slip_ocr,
    verify_whatsapp_signature,
)
from app.services.speech_service import transcribe_uploaded_audio
from app.services.telemetry_service import upsert_session_event
from app.services.whatsapp_outbound_service import (
    ActionTokenError,
    build_approval_whatsapp_notification,
    consume_whatsapp_action_token,
)

router = APIRouter(prefix="/intake", tags=["intake"])


class WhatsAppTextIntakeRequest(BaseModel):
    text: str
    sender_ref: Optional[str] = None
    external_message_id: Optional[str] = None
    selected_warehouse_id: Optional[int] = None
    draft_id: Optional[str] = None


@router.get("/events")
def list_intake_events(
    response: Response,
    limit: PageLimit = 30,
    cursor: PageCursor = None,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    query = db.query(IntakeEvent).filter(IntakeEvent.distributor_id == current_user.distributor_id)
    rows = page_by_id(query, response, IntakeEvent.id, limit, cursor, descending=True)
    return [
        {
            "id": r.id,
            "channel": r.channel,
            "external_message_id": r.external_message_id,
            "extracted_text": r.extracted_text,
            "confidence": float(r.confidence) if r.confidence is not None else None,
            "uncertain_fields_json": r.uncertain_fields_json,
            "processing_state": r.processing_state,
            "draft_id": r.draft_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/whatsapp-text")
def intake_whatsapp_text(
    req: WhatsAppTextIntakeRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    service = IntakeService(db, distributor_id=current_user.distributor_id)
    try:
        res = service.ingest_whatsapp_text(
            text=req.text,
            user_id=current_user.id,
            external_message_id=req.external_message_id,
            sender_ref=req.sender_ref,
            selected_warehouse_id=req.selected_warehouse_id,
            draft_id=req.draft_id,
        )
        vr = res["voice_response"]
        upsert_session_event(
            db,
            distributor_id=current_user.distributor_id,
            intake_channel="WHATSAPP_TEXT",
            outcome="CLARIFICATION" if vr.step == "CLARIFICATION" else ("FAILED" if vr.step == "FAILED" else "STARTED"),
            draft_id=vr.draft.draft_id if vr.draft else req.draft_id,
            routine_eligible_at_intake=(vr.risk_tier == "LOW_RISK_ROUTINE"),
            clarification_delta=1 if vr.step == "CLARIFICATION" else 0,
            user_id=current_user.id,
        )
        return {
            "intake_event_id": res["intake_event_id"],
            "channel": res["channel"],
            "voice_response": vr.model_dump(),
        }
    except DuplicateIntakeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/voice-note")
async def intake_voice_note(
    file: UploadFile = File(...),
    language: Optional[str] = Form(default="auto"),
    external_message_id: Optional[str] = Form(default=None),
    selected_warehouse_id: Optional[int] = Form(default=None),
    draft_id: Optional[str] = Form(default=None),
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    content = await file.read()
    service = IntakeService(db, distributor_id=current_user.distributor_id)
    def precheck() -> None:
        service._check_duplicate_message(external_message_id)
        db.rollback()

    try:
        await run_in_threadpool(precheck)
        pre_stt = await run_cpu_inference(
            transcribe_uploaded_audio,
            content,
            file.filename or "note.wav",
            language_hint=language,
        )

        def persist():
            res = service.ingest_voice_note(
                audio_bytes=content,
                filename=file.filename or "note.wav",
                user_id=current_user.id,
                language=language,
                external_message_id=external_message_id,
                selected_warehouse_id=selected_warehouse_id,
                draft_id=draft_id,
                precomputed_stt=pre_stt,
            )
            vr = res["voice_response"]
            upsert_session_event(
                db,
                distributor_id=current_user.distributor_id,
                intake_channel="VOICE_NOTE",
                outcome="CLARIFICATION" if vr.step == "CLARIFICATION" else ("FAILED" if vr.step == "FAILED" else "STARTED"),
                draft_id=vr.draft.draft_id if vr.draft else draft_id,
                routine_eligible_at_intake=(vr.risk_tier == "LOW_RISK_ROUTINE"),
                clarification_delta=1 if vr.step == "CLARIFICATION" else 0,
                user_id=current_user.id,
            )
            return {
                "intake_event_id": res["intake_event_id"],
                "channel": res["channel"],
                "stt": res["stt"],
                "voice_response": vr.model_dump(),
            }

        return await run_in_threadpool(persist)
    except DuplicateIntakeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/slip-ocr")
async def intake_slip_ocr(
    file: UploadFile = File(...),
    external_message_id: Optional[str] = Form(default=None),
    selected_warehouse_id: Optional[int] = Form(default=None),
    draft_id: Optional[str] = Form(default=None),
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    content = await file.read()
    service = IntakeService(db, distributor_id=current_user.distributor_id)
    def precheck() -> None:
        service._check_duplicate_message(external_message_id)
        db.rollback()

    try:
        await run_in_threadpool(precheck)
        pre_ocr = await run_cpu_inference(
            extract_slip_ocr,
            content,
            file.filename or "slip.png",
        )

        def persist():
            res = service.ingest_slip_image(
                image_bytes=content,
                filename=file.filename or "slip.png",
                user_id=current_user.id,
                external_message_id=external_message_id,
                selected_warehouse_id=selected_warehouse_id,
                draft_id=draft_id,
                precomputed_ocr=pre_ocr,
            )
            vr = res["voice_response"]
            upsert_session_event(
                db,
                distributor_id=current_user.distributor_id,
                intake_channel="HANDWRITTEN_SLIP",
                outcome="CLARIFICATION" if vr.step == "CLARIFICATION" else ("FAILED" if vr.step == "FAILED" else "STARTED"),
                draft_id=vr.draft.draft_id if vr.draft else draft_id,
                routine_eligible_at_intake=(vr.risk_tier == "LOW_RISK_ROUTINE"),
                clarification_delta=1 if vr.step == "CLARIFICATION" else 0,
                user_id=current_user.id,
            )
            return {
                "intake_event_id": res["intake_event_id"],
                "channel": res["channel"],
                "ocr": res["ocr"],
                "voice_response": vr.model_dump(),
            }

        return await run_in_threadpool(persist)
    except DuplicateIntakeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/whatsapp/webhook")
def verify_whatsapp_webhook(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    if not settings.WHATSAPP_WEBHOOK_ENABLED or not settings.WHATSAPP_VERIFY_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp live webhook disabled (BLOCKED_EXTERNAL): configure WHATSAPP_WEBHOOK_ENABLED.",
        )
    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_VERIFY_TOKEN:
        return Response(content=hub_challenge or "", media_type="text/plain")
    raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook verification token")


@router.post("/whatsapp/webhook")
async def receive_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db, scope="function"),
):
    if not settings.WHATSAPP_WEBHOOK_ENABLED or not settings.WHATSAPP_APP_SECRET:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp live webhook disabled (BLOCKED_EXTERNAL): configure WHATSAPP_WEBHOOK_ENABLED and WHATSAPP_APP_SECRET.",
        )

    raw_body = await request.body()
    if not verify_whatsapp_signature(raw_body, x_hub_signature_256, settings.WHATSAPP_APP_SECRET):
        raise HTTPException(status_code=401, detail="Invalid X-Hub-Signature-256")

    payload = await request.json()
    entries = payload.get("entry") or []
    ingested: List[Dict[str, Any]] = []

    # Resolve primary active operator for distributor=1 webhook routing (never commits orders directly)
    op = (
        db.query(User)
        .filter(User.distributor_id == 1, User.role.in_(["operator", "owner"]), User.is_active == True)
        .order_by(User.id.asc())
        .first()
    )
    if not op:
        raise HTTPException(status_code=503, detail="No active operator available for intake routing")

    service = IntakeService(db, distributor_id=op.distributor_id)
    for entry in entries:
        for change in entry.get("changes") or []:
            msgs = (change.get("value") or {}).get("messages") or []
            for m in msgs:
                msg_id = m.get("id")
                sender = m.get("from")
                body = ((m.get("text") or {}).get("body") or "").strip()
                if not body:
                    continue
                try:
                    res = service.ingest_whatsapp_text(
                        text=body,
                        user_id=op.id,
                        external_message_id=msg_id,
                        sender_ref=sender,
                        channel="WHATSAPP_WEBHOOK",
                    )
                    ingested.append({"external_message_id": msg_id, "intake_event_id": res["intake_event_id"], "draft_id": res["voice_response"].draft.draft_id})
                except DuplicateIntakeError:
                    ingested.append({"external_message_id": msg_id, "duplicate": True})

    return {"accepted": True, "processed": ingested}


class ExecuteWhatsAppActionRequest(BaseModel):
    token: str
    decision: str = "APPROVE"  # APPROVE or REJECT
    owner_pin: Optional[str] = None
    notes: Optional[str] = None


@router.post("/whatsapp/send-approval/{approval_id}")
def send_whatsapp_approval_notification(
    approval_id: int,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    appr = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.distributor_id == current_user.distributor_id,
        )
        .first()
    )
    if not appr:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return build_approval_whatsapp_notification(db, appr, current_user.id)


@router.post("/whatsapp/execute-action")
def execute_whatsapp_signed_action(
    req: ExecuteWhatsAppActionRequest,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    if not req.owner_pin or not verify_pin(req.owner_pin, owner.pin_hash):
        raise HTTPException(status_code=401, detail="Valid Owner PIN required to execute WhatsApp approval action.")

    try:
        payload = consume_whatsapp_action_token(db, req.token, expected_action_type="APPROVAL_ACTION")
    except ActionTokenError as e:
        raise HTTPException(status_code=401, detail=str(e))

    if int(payload.get("did", 0)) != owner.distributor_id:
        raise HTTPException(status_code=403, detail="Cross-distributor action token rejected.")

    from app.api.endpoints.approvals import process_approval_action
    from app.schemas.schemas import ApprovalActionRequest

    return process_approval_action(
        ApprovalActionRequest(
            approval_id=int(payload["tid"]),
            action=req.decision,
            owner_pin=req.owner_pin,
            notes=req.notes or "Approved via signed WhatsApp action token",
        ),
        owner=owner,
        db=db,
    )
