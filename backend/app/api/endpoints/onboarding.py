import io
import csv
from decimal import Decimal
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.models import Product, Customer, Warehouse, Inventory, User, Order, OrderItem, OrderDraftRecord, ApprovalRequest, TallyQueue, AuditLog
from app.seed_data import seed_database

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

class BusinessProfileUpdate(BaseModel):
    business_name: str
    gstin: Optional[str] = None
    city: str = "Delhi NCR"
    primary_warehouse_name: str = "Main Godown"
    primary_warehouse_code: str = "MAIN"
    primary_warehouse_address: str = "Delhi, India"

class CSVImportResult(BaseModel):
    entity: str
    total_rows: int
    imported_count: int
    skipped_count: int
    errors: List[str]

@router.get("/status")
def get_onboarding_status(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    did = current_user.distributor_id
    products_count = db.query(Product).filter(Product.distributor_id == did).count()
    customers_count = db.query(Customer).filter(Customer.distributor_id == did).count()
    warehouses_count = db.query(Warehouse).filter(Warehouse.distributor_id == did).count()
    users_count = db.query(User).filter(User.distributor_id == did).count()

    is_setup_complete = products_count > 0 and customers_count > 0 and warehouses_count > 0

    return {
        "is_setup_complete": is_setup_complete,
        "products_count": products_count,
        "customers_count": customers_count,
        "warehouses_count": warehouses_count,
        "users_count": users_count
    }

# 1. Downloadable CSV Templates
@router.get("/templates/products.csv")
def download_products_template(_owner: User = Depends(require_roles("owner"))):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["sku", "brand", "category", "model_name", "wattage", "color_cct", "pack_size", "base_price", "gst_rate", "reorder_level", "aliases"])
    writer.writerow(["PHIL-18W-CW-PNL", "Philips", "Panel Light", "UltraSlim Square LED Panel 18W", "18", "Cool White", "20", "240.00", "18.00", "50", "philips 18 watt panel, square panel"])
    writer.writerow(["HAVL-36W-CW-BAT", "Havells", "Batten Light", "Platina 4ft LED Batten 36W", "36", "Cool White", "25", "290.00", "18.00", "30", "havells batten, 36 watt patti"])
    
    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=products_template.csv"}
    )

@router.get("/templates/customers.csv")
def download_customers_template(_owner: User = Depends(require_roles("owner"))):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["code", "name", "phone", "gstin", "city", "state", "credit_limit", "outstanding_balance", "tier", "payment_terms", "alias_names"])
    writer.writerow(["CUST-001", "Sharma Traders", "+91 98101 11223", "07AAACS1429B1Z2", "Rohini, Delhi", "Delhi", "150000.00", "15000.00", "A", "15_days", "sharma, sharma ji rohini"])
    writer.writerow(["CUST-002", "Gupta Light House", "+91 98103 33445", "07AAACG3429D1Z4", "Lajpat Nagar, Delhi", "Delhi", "250000.00", "45000.00", "A", "30_days", "gupta lights, gupta ji"])

    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=customers_template.csv"}
    )

@router.get("/templates/inventory.csv")
def download_inventory_template(_owner: User = Depends(require_roles("owner"))):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["product_sku", "warehouse_code", "on_hand", "damaged", "blocked"])
    writer.writerow(["PHIL-18W-CW-PNL", "BAWANA", "300", "5", "0"])
    writer.writerow(["HAVL-36W-CW-BAT", "BAWANA", "30", "0", "0"])

    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=inventory_template.csv"}
    )

async def _read_csv_upload(file: UploadFile) -> csv.DictReader:
    content = await file.read()
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        decoded = content.decode("latin-1")
    return csv.DictReader(io.StringIO(decoded))


# 2. Upload and Process CSVs
@router.post("/import/products", response_model=CSVImportResult)
async def import_products_csv(
    file: UploadFile = File(...),
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors = []
    imported = 0
    skipped = 0
    total = 0

    for idx, row in enumerate(reader, start=2):
        total += 1
        sku = (row.get("sku") or "").strip()
        brand = (row.get("brand") or "").strip()
        model_name = (row.get("model_name") or "").strip()

        if not sku or not brand or not model_name:
            errors.append(f"Row {idx}: Missing mandatory sku, brand, or model_name.")
            skipped += 1
            continue

        existing = db.query(Product).filter(Product.distributor_id == did, Product.sku == sku).first()
        if existing:
            skipped += 1
            continue

        try:
            prod = Product(
                distributor_id=did,
                sku=sku,
                brand=brand,
                category=(row.get("category") or "Lighting").strip(),
                model_name=model_name,
                wattage=int(row["wattage"]) if row.get("wattage") and row["wattage"].strip().isdigit() else None,
                color_cct=(row.get("color_cct") or "").strip() or None,
                pack_size=int(row["pack_size"]) if row.get("pack_size") and row["pack_size"].strip().isdigit() else 20,
                unit="PCS",
                base_price=Decimal(row.get("base_price", "100.00").strip() or "100.00"),
                gst_rate=Decimal(row.get("gst_rate", "18.00").strip() or "18.00"),
                reorder_level=int(row.get("reorder_level", "30").strip() or "30"),
                aliases=(row.get("aliases") or "").strip() or None
            )
            db.add(prod)
            imported += 1
        except Exception as e:
            errors.append(f"Row {idx} ({sku}): {str(e)}")
            skipped += 1

    db.commit()
    return CSVImportResult(
        entity="Products",
        total_rows=total,
        imported_count=imported,
        skipped_count=skipped,
        errors=errors[:10]
    )

@router.post("/import/customers", response_model=CSVImportResult)
async def import_customers_csv(
    file: UploadFile = File(...),
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors = []
    imported = 0
    skipped = 0
    total = 0

    for idx, row in enumerate(reader, start=2):
        total += 1
        code = (row.get("code") or "").strip()
        name = (row.get("name") or "").strip()
        phone = (row.get("phone") or "").strip()

        if not code or not name or not phone:
            errors.append(f"Row {idx}: Missing mandatory code, name, or phone.")
            skipped += 1
            continue

        existing = db.query(Customer).filter(Customer.distributor_id == did, Customer.code == code).first()
        if existing:
            skipped += 1
            continue

        try:
            cust = Customer(
                distributor_id=did,
                code=code,
                name=name,
                phone=phone,
                gstin=(row.get("gstin") or "").strip() or None,
                city=(row.get("city") or "Delhi").strip(),
                state=(row.get("state") or "Delhi").strip(),
                credit_limit=Decimal(row.get("credit_limit", "100000.00").strip() or "100000.00"),
                outstanding_balance=Decimal(row.get("outstanding_balance", "0.00").strip() or "0.00"),
                tier=(row.get("tier") or "A").strip(),
                payment_terms=(row.get("payment_terms") or "15_days").strip(),
                alias_names=(row.get("alias_names") or "").strip() or None
            )
            db.add(cust)
            imported += 1
        except Exception as e:
            errors.append(f"Row {idx} ({code}): {str(e)}")
            skipped += 1

    db.commit()
    return CSVImportResult(
        entity="Customers",
        total_rows=total,
        imported_count=imported,
        skipped_count=skipped,
        errors=errors[:10]
    )

@router.post("/import/inventory", response_model=CSVImportResult)
async def import_inventory_csv(
    file: UploadFile = File(...),
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors = []
    imported = 0
    skipped = 0
    total = 0

    for idx, row in enumerate(reader, start=2):
        total += 1
        sku = (row.get("product_sku") or "").strip()
        wh_code = (row.get("warehouse_code") or "").strip()

        prod = db.query(Product).filter(Product.distributor_id == did, Product.sku == sku).first()
        wh = db.query(Warehouse).filter(Warehouse.distributor_id == did, Warehouse.code == wh_code).first()

        if not prod:
            errors.append(f"Row {idx}: Product with SKU '{sku}' not found.")
            skipped += 1
            continue
        if not wh:
            errors.append(f"Row {idx}: Warehouse with code '{wh_code}' not found.")
            skipped += 1
            continue

        on_hand = int(row.get("on_hand", "0").strip() or "0")
        damaged = int(row.get("damaged", "0").strip() or "0")
        blocked = int(row.get("blocked", "0").strip() or "0")

        inv = db.query(Inventory).filter(
            Inventory.distributor_id == did,
            Inventory.product_id == prod.id,
            Inventory.warehouse_id == wh.id
        ).first()

        if inv:
            inv.on_hand = on_hand
            inv.damaged = damaged
            inv.blocked = blocked
            inv.version += 1
        else:
            inv = Inventory(
                distributor_id=did,
                warehouse_id=wh.id,
                product_id=prod.id,
                on_hand=on_hand,
                reserved=0,
                damaged=damaged,
                blocked=blocked
            )
            db.add(inv)
        imported += 1

    db.commit()
    return CSVImportResult(
        entity="Inventory",
        total_rows=total,
        imported_count=imported,
        skipped_count=skipped,
        errors=errors[:10]
    )

# 3. Demo / Testing Helper Utilities (Explicitly guarded)
@router.post("/load-sample-catalog")
def load_sample_catalog(_owner: User = Depends(require_roles("owner")), db: Session = Depends(get_db)):
    if settings.APP_ENV == "production" or (settings.APP_ENV != "test" and not settings.ALLOW_DEMO_SEED):
        raise HTTPException(status_code=403, detail="Demo seed is disabled in production.")
    seed_database()
    return {
        "success": True,
        "message": "Loaded 100 verified lighting SKUs, 20 Delhi NCR customers, and 3 godowns for testing."
    }

@router.post("/reset-to-empty")
def reset_database_to_empty(owner: User = Depends(require_roles("owner")), db: Session = Depends(get_db)):
    if settings.APP_ENV == "production" or (settings.APP_ENV != "test" and not settings.ALLOW_DEMO_SEED):
        raise HTTPException(status_code=403, detail="Destructive demo reset is disabled in production.")
    did = owner.distributor_id
    # Safely clear transactional/catalog data for this tenant while preserving AuditLog & users
    order_ids_sq = db.query(Order.id).filter(Order.distributor_id == did)
    db.query(OrderDraftRecord).filter(OrderDraftRecord.distributor_id == did).delete(synchronize_session=False)
    db.query(OrderItem).filter(OrderItem.order_id.in_(order_ids_sq)).delete(synchronize_session=False)
    db.query(TallyQueue).filter(TallyQueue.distributor_id == did).delete(synchronize_session=False)
    db.query(ApprovalRequest).filter(ApprovalRequest.distributor_id == did).delete(synchronize_session=False)
    db.query(Order).filter(Order.distributor_id == did).delete(synchronize_session=False)
    db.query(Inventory).filter(Inventory.distributor_id == did).delete(synchronize_session=False)
    db.query(Product).filter(Product.distributor_id == did).delete(synchronize_session=False)
    db.query(Customer).filter(Customer.distributor_id == did).delete(synchronize_session=False)
    db.add(AuditLog(
        distributor_id=did,
        entity_type="SYSTEM",
        action="DEMO_DATA_RESET",
        user_id=owner.id,
        details=f"Owner {owner.username} reset demo business tables while preserving audit history.",
    ))
    db.commit()
    return {
        "success": True,
        "message": "Database reset to clean state (audit trail preserved). Ready for CSV onboarding."
    }
