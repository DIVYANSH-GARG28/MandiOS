from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.core.database import begin_immediate_write, get_db
from app.core.security import get_current_user, require_roles
from app.models.models import AuditLog, Inventory, Product, User, Warehouse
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
    begin_immediate_write(db)
    dist_id = owner.distributor_id
    prod = db.query(Product).filter(Product.id == req.product_id, Product.distributor_id == dist_id).first()
    wh = db.query(Warehouse).filter(Warehouse.id == req.warehouse_id, Warehouse.distributor_id == dist_id).first()
    if not prod or not wh:
        raise HTTPException(status_code=404, detail="Product or warehouse not found in this distributor.")

    inv = db.query(Inventory).filter(
        Inventory.distributor_id == dist_id,
        Inventory.product_id == req.product_id,
        Inventory.warehouse_id == req.warehouse_id
    ).with_for_update().first()
    if not inv:
        inv = Inventory(
            distributor_id=dist_id,
            product_id=req.product_id,
            warehouse_id=req.warehouse_id,
            on_hand=max(0, req.on_hand_delta),
            reserved=0,
            damaged=max(0, req.damaged_delta),
            blocked=max(0, req.blocked_delta)
        )
        db.add(inv)
        db.flush()
    else:
        new_on_hand = max(0, inv.on_hand + req.on_hand_delta)
        new_damaged = max(0, inv.damaged + req.damaged_delta)
        new_blocked = max(0, inv.blocked + req.blocked_delta)
        cas = db.execute(
            update(Inventory)
            .where(Inventory.id == inv.id, Inventory.version == inv.version)
            .values(
                on_hand=new_on_hand,
                damaged=new_damaged,
                blocked=new_blocked,
                version=Inventory.version + 1,
            )
        )
        if cas.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Concurrent inventory adjustment detected; retry.")
        db.expire(inv)
        inv = db.query(Inventory).filter(Inventory.id == inv.id).first()
    db.add(AuditLog(
        distributor_id=dist_id,
        entity_type="INVENTORY",
        entity_id=inv.id,
        action="INVENTORY_ADJUSTED",
        user_id=owner.id,
        details=f"Product {req.product_id} WH {req.warehouse_id} delta on_hand={req.on_hand_delta}, damaged={req.damaged_delta}, blocked={req.blocked_delta}",
    ))
    db.commit()
    db.refresh(inv)
    return {"success": True, "available_stock": inv.available_stock}
