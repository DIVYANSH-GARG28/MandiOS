from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.models import Customer, Product
from app.schemas.schemas import VoiceProcessRequest, VoiceProcessResponse, OrderDraft, OrderDraftItem
from app.services.voice_service import VoiceService
from pydantic import BaseModel
from typing import Any

router = APIRouter(prefix="/voice", tags=["voice"])

class ClarificationApplyRequest(BaseModel):
    field: str
    value: Any
    draft: OrderDraft
    user_id: int = 1

@router.post("/process", response_model=VoiceProcessResponse)
def process_voice_input(req: VoiceProcessRequest, db: Session = Depends(get_db)):
    service = VoiceService(db)
    return service.process_voice_turn(req)

@router.post("/apply-clarification", response_model=VoiceProcessResponse)
def apply_clarification(req: ClarificationApplyRequest, db: Session = Depends(get_db)):
    service = VoiceService(db)
    draft = req.draft

    # Apply selected clarification value directly to the draft
    if req.field == "customer":
        cust = db.query(Customer).filter(Customer.id == req.value).first()
        if cust:
            draft.customer_id = cust.id
            draft.customer_name = cust.name
    elif req.field == "product":
        prod = db.query(Product).filter(Product.id == req.value).first()
        if prod:
            # Update product item
            qty = draft.items[0].quantity if draft.items else 50
            unit = draft.items[0].pack_units if draft.items else "PCS"
            cartons = draft.items[0].cartons if draft.items else None
            unit_price = prod.base_price
            item_total = unit_price * qty
            gst = (item_total * prod.gst_rate) / Decimal("100.00")

            draft.items = [OrderDraftItem(
                product_id=prod.id,
                sku=prod.sku,
                brand=prod.brand,
                wattage=prod.wattage,
                color_cct=prod.color_cct,
                quantity=qty,
                pack_units=unit,
                cartons=cartons,
                unit_price=unit_price,
                total_price=item_total,
                gst_amount=gst,
                resolved=True,
                notes=f"Pack size: {prod.pack_size} pcs/carton"
            )]
            draft.subtotal = item_total
            draft.gst_amount = gst
            draft.total_amount = item_total + gst

    # Now re-validate with updated draft
    synth_text = f"Clarification applied for {req.field}"
    synth_req = VoiceProcessRequest(
        text=synth_text,
        existing_draft=draft,
        user_id=req.user_id
    )
    return service.process_voice_turn(synth_req)
