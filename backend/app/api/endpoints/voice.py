from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import require_roles
from app.models.models import Customer, Product, User, Warehouse
from app.schemas.schemas import VoiceProcessRequest, VoiceProcessResponse, OrderDraft
from app.services.voice_service import VoiceService

router = APIRouter(prefix="/voice", tags=["voice"])


class ClarificationApplyRequest(BaseModel):
    field: str
    value: Any
    draft: OrderDraft


@router.post("/process", response_model=VoiceProcessResponse)
def process_voice_input(
    req: VoiceProcessRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db),
):
    req.user_id = current_user.id
    service = VoiceService(db, distributor_id=current_user.distributor_id)
    return service.process_voice_turn(req)


@router.post("/apply-clarification", response_model=VoiceProcessResponse)
def apply_clarification(
    req: ClarificationApplyRequest,
    current_user: User = Depends(require_roles("operator", "owner")),
    db: Session = Depends(get_db),
):
    dist_id = current_user.distributor_id
    service = VoiceService(db, distributor_id=dist_id)
    draft = req.draft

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
        if draft.items and draft.items[0].product_id:
            prod = db.query(Product).filter(Product.id == draft.items[0].product_id, Product.distributor_id == dist_id).first()
            if prod:
                draft.items = [service.build_resolved_item(prod, qty, "PCS")]
        elif draft.items:
            draft.items[0].quantity = qty
            draft.items[0].pack_units = "PCS"
            draft.items[0].cartons = None
    elif req.field == "product":
        prod = db.query(Product).filter(Product.id == req.value, Product.distributor_id == dist_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")
        qty = draft.items[0].quantity if draft.items else 0
        unit = draft.items[0].pack_units if draft.items else "PCS"
        draft.items = [service.build_resolved_item(prod, qty, unit)]
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported clarification field: {req.field}")

    return service.validate_and_build_response(
        draft=draft,
        raw_text=f"Selected {req.field}",
        normalized=f"selected {req.field}",
        intent="CREATE_ORDER",
    )
