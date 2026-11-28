from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.models import Inventory, Product, Warehouse
from app.schemas.schemas import InventoryRead, ProductRead
from pydantic import BaseModel

router = APIRouter(prefix="/inventory", tags=["inventory"])

class InventoryAdjustRequest(BaseModel):
    product_id: int
    warehouse_id: int
    on_hand_delta: int = 0
    damaged_delta: int = 0
    blocked_delta: int = 0

@router.get("", response_model=List[InventoryRead])
def get_inventory(
    warehouse_id: Optional[int] = None,
    brand: Optional[str] = None,
    category: Optional[str] = None,
    db: Session = Depends(get_db)
):
    query = db.query(Inventory).join(Product).join(Warehouse)
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    if brand:
        query = query.filter(Product.brand.ilike(f"%{brand}%"))
    if category:
        query = query.filter(Product.category.ilike(f"%{category}%"))

    items = query.all()
    results = []
    for inv in items:
        avail = max(0, inv.on_hand - inv.reserved - inv.damaged - inv.blocked)
        results.append(InventoryRead(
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
            available_stock=avail,
            updated_at=inv.updated_at
        ))
    return results

@router.get("/products", response_model=List[ProductRead])
def get_products(db: Session = Depends(get_db)):
    return db.query(Product).filter(Product.is_active == True).all()

@router.post("/adjust")
def adjust_inventory(req: InventoryAdjustRequest, db: Session = Depends(get_db)):
    inv = db.query(Inventory).filter(
        Inventory.product_id == req.product_id,
        Inventory.warehouse_id == req.warehouse_id
    ).first()
    if not inv:
        inv = Inventory(
            product_id=req.product_id,
            warehouse_id=req.warehouse_id,
            on_hand=max(0, req.on_hand_delta),
            reserved=0,
            damaged=max(0, req.damaged_delta),
            blocked=max(0, req.blocked_delta)
        )
        db.add(inv)
    else:
        inv.on_hand = max(0, inv.on_hand + req.on_hand_delta)
        inv.damaged = max(0, inv.damaged + req.damaged_delta)
        inv.blocked = max(0, inv.blocked + req.blocked_delta)
        inv.version += 1
    db.commit()
    db.refresh(inv)
    return {"success": True, "available_stock": inv.available_stock}
