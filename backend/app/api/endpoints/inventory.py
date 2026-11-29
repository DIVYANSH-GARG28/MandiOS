from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import String, and_, cast, func, or_
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.pagination import PageCursor, PageLimit, page_by_id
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
    response: Response,
    warehouse_id: Optional[int] = None,
    brand: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = Query(None, max_length=150),
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    did = current_user.distributor_id
    inventory_rows = db.query(
        Inventory.id, Inventory.warehouse_id, Warehouse.name.label("warehouse_name"),
        Inventory.product_id, Product.sku, Product.brand, Product.model_name, Product.color_cct,
        Inventory.on_hand, Inventory.reserved, Inventory.damaged, Inventory.blocked, Inventory.updated_at,
    ).join(Product, and_(Inventory.product_id == Product.id, Product.distributor_id == did)).join(
        Warehouse, and_(Inventory.warehouse_id == Warehouse.id, Warehouse.distributor_id == did)
    ).filter(Inventory.distributor_id == did)
    if warehouse_id:
        inventory_rows = inventory_rows.filter(Inventory.warehouse_id == warehouse_id)
    if brand:
        inventory_rows = inventory_rows.filter(Product.brand.icontains(brand, autoescape=True))
    if category:
        inventory_rows = inventory_rows.filter(Product.category.icontains(category, autoescape=True))
    if search and (term := search.strip()):
        description = Product.brand + " " + Product.model_name + " (" + func.coalesce(Product.color_cct, "") + ")"
        inventory_rows = inventory_rows.filter(or_(
            Product.sku.icontains(term, autoescape=True),
            description.icontains(term, autoescape=True),
            (cast(Product.wattage, String) + "W").icontains(term, autoescape=True),
        ))

    return [
        InventoryRead(
            id=row.id, warehouse_id=row.warehouse_id, warehouse_name=row.warehouse_name,
            product_id=row.product_id, product_sku=row.sku,
            product_name=f"{row.brand} {row.model_name} ({row.color_cct or ''})",
            on_hand=row.on_hand, reserved=row.reserved, damaged=row.damaged, blocked=row.blocked,
            available_stock=row.on_hand - row.reserved - row.damaged - row.blocked, updated_at=row.updated_at,
        )
        for row in page_by_id(inventory_rows, response, Inventory.id, limit, cursor)
    ]


@router.get("/products", response_model=List[ProductRead])
def get_products(
    response: Response,
    search: Optional[str] = Query(None, max_length=150),
    limit: PageLimit = 50,
    cursor: PageCursor = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db, scope="function"),
):
    query = db.query(Product).filter(Product.distributor_id == current_user.distributor_id, Product.is_active.is_(True))
    if search and (term := search.strip()):
        query = query.filter(or_(
            Product.sku.icontains(term, autoescape=True), Product.model_name.icontains(term, autoescape=True),
        ))
    return page_by_id(query, response, Product.id, limit, cursor)


@router.post("/adjust")
def adjust_inventory(
    req: InventoryAdjustRequest,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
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
