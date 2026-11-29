from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import Inventory, Product, User, Warehouse
from app.schemas.schemas import InventoryRead, ProductRead
from app.services.validation_service import InventoryInvariantError, ValidationService
from pydantic import BaseModel

router = APIRouter(prefix="/inventory", tags=["inventory"])

class InventoryAdjustRequest(BaseModel):
    product_id: int
    warehouse_id: int
    on_hand_delta: int = 0
    damaged_delta: int = 0
    blocked_delta: int = 0
    reason: Optional[str] = None

@router.get("", response_model=List[InventoryRead])
def get_inventory(
    warehouse_id: Optional[int] = None,
    brand: Optional[str] = None,
    category: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Inventory).join(Product).join(Warehouse).filter(
        Inventory.distributor_id == current_user.distributor_id
    )
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    if brand:
        query = query.filter(Product.brand.ilike(f"%{brand}%"))
    if category:
        query = query.filter(Product.category.ilike(f"%{category}%"))

    items = query.all()
    return [
        InventoryRead(
            id=inv.id,
            warehouse_id=inv.warehouse_id,
            warehouse_name=inv.warehouse.name,
            product_id=inv.product_id,
            product_sku=inv.product.sku,
            product_name=f"{inv.product.brand} {inv.product.model_name} ({inv.product.color_cct or ''})",
            on_hand=inv.on_hand,
            reserved=inv.reserved,
            damaged=inv.damaged,
            blocked=inv.blocked,
            available_stock=inv.available_stock,
            updated_at=inv.updated_at,
        )
        for inv in items
    ]

@router.get("/products", response_model=List[ProductRead])
def get_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Product).filter(
        Product.distributor_id == current_user.distributor_id,
        Product.is_active == True,
    ).all()

@router.post("/adjust")
def adjust_inventory(
    req: InventoryAdjustRequest,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    validator = ValidationService(db, distributor_id=owner.distributor_id)
    try:
        inv = validator.apply_inventory_adjustment(
            product_id=req.product_id,
            warehouse_id=req.warehouse_id,
            on_hand_delta=req.on_hand_delta,
            damaged_delta=req.damaged_delta,
            blocked_delta=req.blocked_delta,
            actor_id=owner.id,
            reason=req.reason,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InventoryInvariantError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {
        "success": True,
        "inventory_id": inv.id,
        "on_hand": inv.on_hand,
        "reserved": inv.reserved,
        "damaged": inv.damaged,
        "blocked": inv.blocked,
        "available_stock": inv.available_stock,
        "version": inv.version,
    }
