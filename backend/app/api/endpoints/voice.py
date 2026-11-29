import time
from typing import Any, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.models import Customer, OrderDraftRecord, Product, User, Warehouse
from app.schemas.schemas import (
    LearnedAliasSpec,
    OrderDraft,
    OrderRead,
    VoiceProcessRequest,
    VoiceProcessResponse,
)
from app.services.ai_executor import run_cpu_inference
from app.services.catalog_matcher import PRODUCT_CLARIFICATION_REASONS
from app.services.learning_service import record_verified_alias
from app.services.order_service import ConcurrencyConflictError, IdempotencyConflictError, OrderService
from app.services.speech_service import transcribe_uploaded_audio
from app.services.telemetry_service import upsert_session_event
from app.services.voice_service import DraftConflictError, DraftNotFoundError, VoiceService
from app.api.endpoints.orders import _serialize_order

router = APIRouter(prefix="/voice", tags=["voice"])


class ClarificationApplyRequest(BaseModel):
    field: str
    value: Any
    draft: OrderDraft
    item_index: Optional[int] = None
    expected_version: Optional[int] = None


class DraftItemPatchRequest(BaseModel):
    quantity: float = Field(..., gt=0, le=1_000_000)
    pack_units: str = "PCS"
    expected_version: Optional[int] = None


class DraftItemVerifyRequest(BaseModel):
    expected_version: Optional[int] = None
    quantity: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    pack_units: Optional[str] = None


class DraftConfirmRequest(BaseModel):
    idempotency_key: Optional[str] = None
    expected_version: Optional[int] = None
    voice_transcript: Optional[str] = None
    learned_aliases: Optional[list[LearnedAliasSpec]] = None


@router.post("/transcribe")
async def transcribe_voice_audio(
    file: UploadFile = File(...),
    language: Optional[str] = Form(default="auto"),
    _user: User = Depends(require_roles("operator", "owner")),
):
    content = await file.read()
    try:
        result = await run_cpu_inference(
            transcribe_uploaded_audio,
            content,
            file.filename or "audio.wav",
            language_hint=language,
        )
        return result.model_dump()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/process", response_model=VoiceProcessResponse)
def process_voice_input(
    req: VoiceProcessRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    t0 = time.perf_counter()
    req.user_id = current_user.id
    service = VoiceService(db, distributor_id=current_user.distributor_id)
    try:
        resp = service.process_voice_turn(req)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if resp.intent in ("CREATE_ORDER", "CORRECTION", "ADD_ITEM", "REMOVE_ITEM"):
            is_routine = resp.risk_tier == "LOW_RISK_ROUTINE"
            outcome = "CLARIFICATION" if resp.step == "CLARIFICATION" else ("FAILED" if resp.step == "FAILED" else "STARTED")
            upsert_session_event(
                db,
                distributor_id=current_user.distributor_id,
                intake_channel="VOICE_LIVE",
                outcome=outcome,
                draft_id=resp.draft.draft_id if resp.draft else req.draft_id,
                session_id=req.session_id,
                routine_eligible_at_intake=is_routine,
                clarification_delta=1 if resp.step == "CLARIFICATION" else 0,
                exception_delta=1 if (resp.requires_approval or resp.step == "APPROVAL_PENDING") else 0,
                processing_duration_ms=elapsed_ms,
                user_id=current_user.id,
            )
        return resp
    except DraftConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except DraftNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/drafts/current", response_model=Optional[VoiceProcessResponse])
def get_current_draft(
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    service = VoiceService(db, distributor_id=current_user.distributor_id)
    rec = service.get_active_draft_record(current_user.id)
    if not rec:
        return None
    draft = OrderDraft.model_validate_json(rec.payload_json)
    draft.draft_id = rec.id
    draft.version = rec.version
    draft.expires_at = rec.expires_at
    if draft.customer_id and draft.warehouse_id and draft.items and all(it.resolved for it in draft.items):
        return service.validate_and_build_response(
            draft=draft,
            raw_text=rec.last_transcript or "Recovered draft",
            normalized="recovered draft",
            intent="CREATE_ORDER",
            rec=rec,
            user_id=current_user.id,
            persist=False,
        )
    return VoiceProcessResponse(
        step="PARSING",
        speech_response="Pichhla draft recover ho gaya hai. Agla instruction boliye.",
        transcript=rec.last_transcript or "",
        normalized_text="",
        intent="CREATE_ORDER",
        draft=draft,
    )


@router.post("/apply-clarification", response_model=VoiceProcessResponse)
def apply_clarification(
    req: ClarificationApplyRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    dist_id = current_user.distributor_id
    service = VoiceService(db, distributor_id=dist_id)
    draft = req.draft
    rec: Optional[OrderDraftRecord] = None

    if draft.draft_id:
        rec = (
            db.query(OrderDraftRecord)
            .filter(
                OrderDraftRecord.id == draft.draft_id,
                OrderDraftRecord.distributor_id == dist_id,
                OrderDraftRecord.user_id == current_user.id,
            )
            .first()
        )
        if not rec or rec.status in ("CONVERTED", "CANCELLED"):
            raise HTTPException(status_code=404, detail="Order draft not found or closed")
        if req.expected_version is not None and rec.version != req.expected_version:
            raise HTTPException(status_code=409, detail="Draft version conflict. Reload latest draft.")
        draft = OrderDraft.model_validate_json(rec.payload_json)
        draft.draft_id = rec.id
        draft.version = rec.version
        draft.expires_at = rec.expires_at

    if req.field == "customer":
        cust = db.query(Customer).filter(Customer.id == req.value, Customer.distributor_id == dist_id).first()
        if not cust:
            raise HTTPException(status_code=404, detail="Customer not found")
        draft.customer_id = cust.id
        draft.customer_name = cust.name
    elif req.field == "warehouse":
        wh = db.query(Warehouse).filter(Warehouse.id == req.value, Warehouse.distributor_id == dist_id).first()
        if not wh:
            raise HTTPException(status_code=404, detail="Warehouse not found")
        draft.warehouse_id = wh.id
        draft.warehouse_name = wh.name
        draft.warehouse_code = wh.code
    elif req.field == "quantity":
        qty = int(req.value)
        if qty <= 0:
            raise HTTPException(status_code=400, detail="Quantity must be positive")
        idx = req.item_index if (req.item_index is not None and 0 <= req.item_index < len(draft.items)) else next(
            (i for i, x in enumerate(draft.items) if x.quantity <= 0), 0
        )
        if draft.items and 0 <= idx < len(draft.items) and draft.items[idx].product_id:
            prod = db.query(Product).filter(Product.id == draft.items[idx].product_id, Product.distributor_id == dist_id).first()
            if prod:
                draft.items[idx] = service.build_resolved_item(prod, qty, "PCS")
        elif draft.items and 0 <= idx < len(draft.items):
            draft.items[idx].quantity = qty
            draft.items[idx].pack_units = "PCS"
            draft.items[idx].cartons = None
    elif req.field == "product":
        prod = db.query(Product).filter(Product.id == req.value, Product.distributor_id == dist_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")
        idx = req.item_index if (req.item_index is not None and 0 <= req.item_index < len(draft.items)) else next(
            (i for i, x in enumerate(draft.items) if not x.resolved), 0
        )
        if draft.items and 0 <= idx < len(draft.items):
            target = draft.items[idx]
            keep_qty_review = bool(target.quantity_needs_review)
            unit = target.pack_units or "PCS"
            raw_qty = target.cartons if (unit == "CARTON" and target.cartons) else target.quantity
            try:
                updated_item = service.build_resolved_item(prod, raw_qty, unit)
                updated_item.quantity_needs_review = keep_qty_review
                draft.items[idx] = updated_item
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
        else:
            draft.items.append(service.build_resolved_item(prod, 0, "PCS"))
    elif req.field in ("attribute_brand", "attribute_wattage"):
        idx = req.item_index if (req.item_index is not None and 0 <= req.item_index < len(draft.items)) else next(
            (i for i, x in enumerate(draft.items) if not x.resolved), 0
        )
        if not draft.items or not (0 <= idx < len(draft.items)):
            raise HTTPException(status_code=400, detail="No draft item to clarify")
        target = draft.items[idx]
        keep_qty_review = bool(target.quantity_needs_review)
        if req.field == "attribute_brand":
            target.brand = str(req.value)
        else:
            target.wattage = int(req.value)
        prod, prod_cands, reason = service._resolve_single_clause(
            f"{target.brand or ''} {target.wattage or ''}W {target.category or ''}".lower(),
            eff_brand=target.brand,
            eff_wattage=target.wattage,
            eff_color=target.color_cct,
            eff_category=target.category,
            customer_id=draft.customer_id,
        )
        if prod:
            unit = target.pack_units or "PCS"
            raw_qty = target.cartons if (unit == "CARTON" and target.cartons) else target.quantity
            updated_item = service.build_resolved_item(prod, raw_qty, unit)
            updated_item.quantity_needs_review = keep_qty_review
            draft.items[idx] = updated_item
        elif reason in PRODUCT_CLARIFICATION_REASONS and prod_cands:
            speech_msg, opts = service.build_product_clarification(reason, prod_cands, idx)
            service.recalculate_draft_totals(draft)
            persisted = service._persist_draft(draft, rec, current_user.id, "CLARIFICATION", f"Selected {req.field}: {req.value}")
            return VoiceProcessResponse(
                step="CLARIFICATION",
                speech_response=speech_msg,
                transcript=f"Selected {req.field}: {req.value}",
                normalized_text=f"selected {req.field} {req.value}".lower(),
                intent="CREATE_ORDER",
                draft=persisted,
                clarifications=opts,
            )
    elif req.field == "remove_item":
        idx = int(req.value)
        if 0 <= idx < len(draft.items):
            draft.items.pop(idx)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported clarification field: {req.field}")

    resp = service.validate_and_build_response(
        draft=draft,
        raw_text=f"Selected {req.field}",
        normalized=f"selected {req.field}",
        intent="CREATE_ORDER",
        rec=rec,
        user_id=current_user.id,
    )
    upsert_session_event(
        db,
        distributor_id=dist_id,
        intake_channel="VOICE_LIVE",
        outcome="CLARIFICATION" if resp.step == "CLARIFICATION" else ("FAILED" if resp.step == "FAILED" else "STARTED"),
        draft_id=resp.draft.draft_id if resp.draft else draft.draft_id,
        clarification_delta=1,
        exception_delta=1 if resp.requires_approval else 0,
        user_id=current_user.id,
    )
    return resp


@router.patch("/drafts/{draft_id}/items/{line_index}", response_model=VoiceProcessResponse)
def patch_draft_item(
    draft_id: str,
    line_index: int,
    req: DraftItemPatchRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    dist_id = current_user.distributor_id
    rec = (
        db.query(OrderDraftRecord)
        .filter(
            OrderDraftRecord.id == draft_id,
            OrderDraftRecord.distributor_id == dist_id,
            OrderDraftRecord.user_id == current_user.id,
        )
        .first()
    )
    if not rec or rec.status in ("CONVERTED", "CANCELLED"):
        raise HTTPException(status_code=404, detail="Active order draft not found")
    if req.expected_version is not None and rec.version != req.expected_version:
        raise HTTPException(status_code=409, detail="Draft modified concurrently. Reload latest draft.")

    draft = OrderDraft.model_validate_json(rec.payload_json)
    draft.draft_id = rec.id
    draft.version = rec.version
    if line_index < 0 or line_index >= len(draft.items):
        raise HTTPException(status_code=404, detail="Draft item line not found")

    item = draft.items[line_index]
    if not item.product_id:
        raise HTTPException(status_code=400, detail="Cannot edit unresolved draft item quantity before SKU resolution")

    prod = db.query(Product).filter(Product.id == item.product_id, Product.distributor_id == dist_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    service = VoiceService(db, distributor_id=dist_id)
    try:
        qty_val = int(req.quantity) if float(req.quantity).is_integer() else req.quantity
        draft.items[line_index] = service.build_resolved_item(prod, qty_val, req.pack_units.upper())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        return service.validate_and_build_response(
            draft=draft,
            raw_text=f"Updated line {line_index + 1}",
            normalized=f"updated line {line_index + 1}",
            intent="CORRECTION",
            rec=rec,
            user_id=current_user.id,
        )
    except DraftConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/drafts/{draft_id}/items/{line_index}/verify", response_model=VoiceProcessResponse)
def verify_draft_item_quantity(
    draft_id: str,
    line_index: int,
    req: DraftItemVerifyRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    dist_id = current_user.distributor_id
    rec = (
        db.query(OrderDraftRecord)
        .filter(
            OrderDraftRecord.id == draft_id,
            OrderDraftRecord.distributor_id == dist_id,
            OrderDraftRecord.user_id == current_user.id,
        )
        .first()
    )
    if not rec or rec.status in ("CONVERTED", "CANCELLED"):
        raise HTTPException(status_code=404, detail="Active order draft not found")
    if req.expected_version is not None and rec.version != req.expected_version:
        raise HTTPException(status_code=409, detail="Draft modified concurrently. Reload latest draft.")

    draft = OrderDraft.model_validate_json(rec.payload_json)
    draft.draft_id = rec.id
    draft.version = rec.version
    if line_index < 0 or line_index >= len(draft.items):
        raise HTTPException(status_code=404, detail="Draft item line not found")

    item = draft.items[line_index]
    service = VoiceService(db, distributor_id=dist_id)
    if req.quantity is not None and item.product_id:
        prod = db.query(Product).filter(Product.id == item.product_id, Product.distributor_id == dist_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")
        unit = (req.pack_units or item.pack_units or "PCS").upper()
        try:
            qty_val = int(req.quantity) if float(req.quantity).is_integer() else req.quantity
            draft.items[line_index] = service.build_resolved_item(prod, qty_val, unit)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    else:
        if (item.quantity or 0) <= 0:
            raise HTTPException(status_code=400, detail="Quantity must be greater than zero before verifying.")
        item.quantity_needs_review = False

    try:
        return service.validate_and_build_response(
            draft=draft,
            raw_text=f"Verified line {line_index + 1}",
            normalized=f"verified line {line_index + 1}",
            intent="CORRECTION",
            rec=rec,
            user_id=current_user.id,
        )
    except DraftConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.delete("/drafts/{draft_id}/items/{line_index}", response_model=VoiceProcessResponse)
def delete_draft_item(
    draft_id: str,
    line_index: int,
    expected_version: Optional[int] = Query(default=None),
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    dist_id = current_user.distributor_id
    rec = (
        db.query(OrderDraftRecord)
        .filter(
            OrderDraftRecord.id == draft_id,
            OrderDraftRecord.distributor_id == dist_id,
            OrderDraftRecord.user_id == current_user.id,
        )
        .first()
    )
    if not rec or rec.status in ("CONVERTED", "CANCELLED"):
        raise HTTPException(status_code=404, detail="Active order draft not found")
    if expected_version is not None and rec.version != expected_version:
        raise HTTPException(status_code=409, detail="Draft modified concurrently. Reload latest draft.")

    draft = OrderDraft.model_validate_json(rec.payload_json)
    draft.draft_id = rec.id
    draft.version = rec.version
    if line_index < 0 or line_index >= len(draft.items):
        raise HTTPException(status_code=404, detail="Draft item line not found")

    draft.items.pop(line_index)
    service = VoiceService(db, distributor_id=dist_id)
    try:
        return service.validate_and_build_response(
            draft=draft,
            raw_text=f"Removed line {line_index + 1}",
            normalized=f"removed line {line_index + 1}",
            intent="REMOVE_ITEM",
            rec=rec,
            user_id=current_user.id,
        )
    except DraftConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.delete("/drafts/{draft_id}")
def cancel_draft(
    draft_id: str,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    rec = (
        db.query(OrderDraftRecord)
        .filter(
            OrderDraftRecord.id == draft_id,
            OrderDraftRecord.distributor_id == current_user.distributor_id,
            OrderDraftRecord.user_id == current_user.id,
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Draft not found")
    rec.status = "CANCELLED"
    rec.version += 1
    db.commit()
    return {"success": True}


@router.post("/drafts/{draft_id}/confirm", response_model=OrderRead)
def confirm_persistent_draft(
    draft_id: str,
    req: DraftConfirmRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db, scope="function"),
):
    dist_id = current_user.distributor_id
    rec = (
        db.query(OrderDraftRecord)
        .filter(
            OrderDraftRecord.id == draft_id,
            OrderDraftRecord.distributor_id == dist_id,
            OrderDraftRecord.user_id == current_user.id,
        )
        .first()
    )
    if not rec or rec.status in ("CONVERTED", "CANCELLED"):
        raise HTTPException(status_code=404, detail="Active order draft not found")
    if req.expected_version is not None and rec.version != req.expected_version:
        raise HTTPException(status_code=409, detail="Draft version mismatch. Reload latest draft before confirming.")

    draft = OrderDraft.model_validate_json(rec.payload_json)
    if not draft.customer_id or not draft.warehouse_id or not draft.items or any(not it.resolved for it in draft.items):
        raise HTTPException(status_code=400, detail="Draft is incomplete and cannot be confirmed.")
    if any(it.quantity_needs_review for it in draft.items):
        raise HTTPException(status_code=400, detail="Audio-derived quantities require explicit verification before confirming.")

    order_service = OrderService(db, distributor_id=dist_id)
    items_data = [
        {
            "product_id": it.product_id,
            "quantity": it.quantity,
            "pack_units": it.pack_units,
            "cartons": it.cartons,
            "notes": it.notes,
        }
        for it in draft.items
    ]
    try:
        order = order_service.create_sales_order(
            customer_id=draft.customer_id,
            warehouse_id=draft.warehouse_id,
            items=items_data,
            user_id=current_user.id,
            voice_transcript=req.voice_transcript or rec.last_transcript,
            idempotency_key=req.idempotency_key or f"DRAFT-{draft_id}-V{rec.version}",
        )
    except (IdempotencyConflictError, ConcurrencyConflictError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    rec.status = "CONVERTED"
    rec.converted_order_id = order.id
    rec.version += 1
    db.commit()
    upsert_session_event(
        db,
        distributor_id=dist_id,
        intake_channel="VOICE_LIVE",
        outcome="PENDING_APPROVAL" if order.status == "PENDING_APPROVAL" else "COMPLETED_AUTOMATED",
        draft_id=draft_id,
        order_id=order.id,
        routine_eligible_at_intake=(order.status != "PENDING_APPROVAL"),
        exception_delta=1 if order.status == "PENDING_APPROVAL" else 0,
        user_id=current_user.id,
    )
    if req.learned_aliases:
        for spec in req.learned_aliases:
            try:
                record_verified_alias(
                    db,
                    distributor_id=dist_id,
                    entity_type=spec.entity_type,
                    entity_id=spec.entity_id,
                    raw_phrase=spec.phrase,
                    user_id=current_user.id,
                    source="CONFIRMED_ORDER",
                    context_customer_id=spec.context_customer_id,
                )
            except ValueError:
                pass
    return _serialize_order(order)
