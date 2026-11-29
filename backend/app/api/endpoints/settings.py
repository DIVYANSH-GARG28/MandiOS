from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import AuditLog, User, Warehouse
from app.schemas.schemas import BusinessRuleRead, BusinessRuleUpdate, UserRead, WarehouseRead
from app.services.policy_service import get_or_create_business_rules

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/warehouses", response_model=List[WarehouseRead])
def get_warehouses(current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    return (
        db.query(Warehouse)
        .filter(Warehouse.distributor_id == current_user.distributor_id, Warehouse.is_active == True)
        .all()
    )


@router.get("/users", response_model=List[UserRead])
def get_demo_users(current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
    return (
        db.query(User)
        .filter(User.distributor_id == current_user.distributor_id, User.is_active == True)
        .all()
    )


@router.get("/business-rules", response_model=BusinessRuleRead)
def get_business_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    rule = get_or_create_business_rules(db, current_user.distributor_id)
    db.commit()
    db.refresh(rule)
    return rule


@router.put("/business-rules", response_model=BusinessRuleRead)
def update_business_rules(
    payload: BusinessRuleUpdate,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    rule = get_or_create_business_rules(db, owner.distributor_id)
    prev_summary = (
        f"v{rule.version} max_amt={rule.routine_max_order_amount}, tiers={rule.allowed_routine_tiers}, "
        f"expiry={rule.approval_expiry_hours}h"
    )
    rule.routine_max_order_amount = payload.routine_max_order_amount
    rule.allowed_routine_tiers = ",".join(
        t.strip().upper() for t in payload.allowed_routine_tiers.split(",") if t.strip()
    ) or "A"
    rule.credit_breach_requires_approval = payload.credit_breach_requires_approval
    rule.max_discount_pct = payload.max_discount_pct
    rule.allow_partial_fulfillment = payload.allow_partial_fulfillment
    rule.approval_expiry_hours = payload.approval_expiry_hours
    rule.max_stock_age_hours = payload.max_stock_age_hours
    rule.version += 1
    rule.updated_by_id = owner.id

    db.add(
        AuditLog(
            distributor_id=owner.distributor_id,
            entity_type="POLICY",
            entity_id=rule.id,
            action="BUSINESS_RULES_UPDATED",
            user_id=owner.id,
            details=(
                f"Owner {owner.username} updated policy to v{rule.version} "
                f"(max_amt={rule.routine_max_order_amount}, tiers={rule.allowed_routine_tiers}, "
                f"expiry={rule.approval_expiry_hours}h; previous: {prev_summary})"
            ),
        )
    )
    db.commit()
    db.refresh(rule)
    return rule


@router.get("/system-info")
def get_system_info(_user: User = Depends(get_current_user)):
    return {
        "platform": "MandiFlow OS — Voice-First Wholesale Sales Execution",
        "market": "Delhi NCR Electrical & Decorative Lighting Wholesale",
        "warehouses": ["Bawana Industrial Godown", "Bhagirath Palace Main Hub", "Noida Sector 63 Depot"],
        "speech_engine": "Browser Web Speech API + Local faster-whisper + RapidFuzz Engine",
        "erp_integration": "Simulated Tally Prime XML Broker (Port 9000)",
        "theme": "White/Light B2B SaaS",
        "version": "1.0.0-MVP",
    }
