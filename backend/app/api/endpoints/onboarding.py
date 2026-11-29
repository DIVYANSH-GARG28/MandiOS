import io
import csv
from decimal import Decimal, InvalidOperation
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import begin_immediate_write, get_db
from app.core.security import get_current_user, require_roles
from app.models.models import Product, ProductEmbedding, Customer, Warehouse, Inventory, User, Order, OrderItem, OrderDraftRecord, IntakeEvent, LearnedAlias, WhatsAppActionToken, OrderSessionEvent, IncidentReport, ApprovalRequest, TallyQueue, AuditLog
from app.services.semantic_matcher import invalidate_catalog_cache, sync_catalog_embeddings
from app.services.validation_service import InventoryInvariantError, validate_inventory_state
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
    updated_count: int = 0
    skipped_count: int
    preview: bool = False
    mode: str = "atomic"
    rolled_back: bool = False
    preview_rows: List[Dict[str, Any]] = []
    errors: List[str]


def _parse_non_negative_int(
    raw: Optional[str],
    field_name: str,
    default: Optional[int] = 0,
) -> Optional[int]:
    txt = (raw or "").strip()
    if not txt:
        return default
    try:
        val = int(txt)
    except ValueError as exc:
        raise ValueError(f"'{field_name}' must be a valid integer (got '{txt}').") from exc
    if val < 0:
        raise ValueError(f"'{field_name}' ({val}) cannot be negative.")
    return val


def _parse_non_negative_decimal(
    raw: Optional[str],
    field_name: str,
    default: str,
) -> Decimal:
    txt = (raw or "").strip() or default
    try:
        val = Decimal(txt)
    except InvalidOperation as exc:
        raise ValueError(f"'{field_name}' must be numeric (got '{txt}').") from exc
    if val < Decimal("0"):
        raise ValueError(f"'{field_name}' ({val}) cannot be negative.")
    return val


def _validate_csv_headers(
    reader: csv.DictReader,
    required_headers: set[str],
    entity_label: str,
) -> Optional[str]:
    headers = {h.strip() for h in (reader.fieldnames or []) if h}
    if not headers:
        return f"{entity_label} CSV is empty or missing headers."
    missing = sorted(required_headers - headers)
    if missing:
        return f"Missing required {entity_label} CSV column(s): {', '.join(missing)}."
    return None


def _finalize_csv_transaction(
    *,
    db: Session,
    distributor_id: int,
    actor_id: int,
    entity: str,
    atomic: bool,
    preview: bool,
    errors: List[str],
    imported: int,
    updated: int,
    skipped: int,
) -> str:
    if preview:
        db.rollback()
        return "preview"
    if errors and atomic:
        db.rollback()
        summary = "; ".join(errors[:5])
        raise HTTPException(
            status_code=400,
            detail=f"Atomic {entity} CSV import failed ({len(errors)} error(s), 0 rows committed): {summary}",
        )
    if errors and not atomic:
        db.add(
            AuditLog(
                distributor_id=distributor_id,
                entity_type="CSV_IMPORT",
                entity_id=distributor_id,
                action="CSV_PARTIAL_IMPORT",
                user_id=actor_id,
                details=(
                    f"{entity} partial import committed imported={imported}, updated={updated}, "
                    f"skipped={skipped}, errors={len(errors)}"
                ),
            )
        )
    db.commit()
    return "partial" if not atomic else "atomic"

@router.get("/status")
def get_onboarding_status(current_user: User = Depends(get_current_user), db: Session = Depends(get_db, scope="function")):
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


# 2. Upload and Process CSVs (with Preview & Upsert modes)
@router.post("/import/products", response_model=CSVImportResult)
async def import_products_csv(
    file: UploadFile = File(...),
    preview: bool = False,
    upsert: bool = False,
    atomic: bool = True,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors: List[str] = []
    preview_rows: List[Dict[str, Any]] = []
    imported = 0
    updated = 0
    skipped = 0
    total = 0
    seen_skus: set[str] = set()

    header_err = _validate_csv_headers(reader, {"sku", "brand", "model_name"}, "Products")
    if header_err:
        errors.append(header_err)
    else:
        if not preview:
            begin_immediate_write(db)
        for idx, row in enumerate(reader, start=2):
            total += 1
            sku = (row.get("sku") or "").strip()
            brand = (row.get("brand") or "").strip()
            model_name = (row.get("model_name") or "").strip()

            if not sku or not brand or not model_name:
                errors.append(f"Row {idx}: Missing mandatory sku, brand, or model_name.")
                skipped += 1
                continue

            if sku in seen_skus:
                errors.append(f"Row {idx} ({sku}): Duplicate sku '{sku}' inside uploaded CSV.")
                skipped += 1
                continue
            seen_skus.add(sku)

            existing = db.query(Product).filter(Product.distributor_id == did, Product.sku == sku).first()
            if existing and not upsert:
                skipped += 1
                if len(preview_rows) < 20:
                    preview_rows.append({"row": idx, "sku": sku, "brand": brand, "action": "SKIP_EXISTING"})
                continue

            try:
                watt_val = _parse_non_negative_int(row.get("wattage"), "wattage", default=None)
                cct_val = (row.get("color_cct") or "").strip() or None
                pack_val = _parse_non_negative_int(row.get("pack_size"), "pack_size", default=20)
                if pack_val is not None and pack_val <= 0:
                    raise ValueError("'pack_size' must be greater than 0.")
                price_val = _parse_non_negative_decimal(row.get("base_price"), "base_price", "100.00")
                if price_val <= Decimal("0"):
                    raise ValueError("'base_price' must be greater than 0.")
                gst_val = _parse_non_negative_decimal(row.get("gst_rate"), "gst_rate", "18.00")
                if gst_val > Decimal("100"):
                    raise ValueError("'gst_rate' cannot exceed 100.")
                reorder_val = _parse_non_negative_int(row.get("reorder_level"), "reorder_level", default=30)
                alias_val = (row.get("aliases") or "").strip() or None
                cat_val = (row.get("category") or "Lighting").strip() or "Lighting"

                if existing:
                    if not preview:
                        existing.brand = brand
                        existing.category = cat_val
                        existing.model_name = model_name
                        existing.wattage = watt_val
                        existing.color_cct = cct_val
                        existing.pack_size = pack_val
                        existing.base_price = price_val
                        existing.gst_rate = gst_val
                        existing.reorder_level = reorder_val
                        if alias_val is not None:
                            existing.aliases = alias_val
                    updated += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "sku": sku, "brand": brand, "price": float(price_val), "action": "UPDATE"})
                else:
                    if not preview:
                        prod = Product(
                            distributor_id=did,
                            sku=sku,
                            brand=brand,
                            category=cat_val,
                            model_name=model_name,
                            wattage=watt_val,
                            color_cct=cct_val,
                            pack_size=pack_val,
                            unit="PCS",
                            base_price=price_val,
                            gst_rate=gst_val,
                            reorder_level=reorder_val,
                            aliases=alias_val,
                        )
                        db.add(prod)
                    imported += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "sku": sku, "brand": brand, "price": float(price_val), "action": "INSERT"})
            except Exception as e:
                errors.append(f"Row {idx} ({sku}): {str(e)}")
                skipped += 1

    mode = _finalize_csv_transaction(
        db=db,
        distributor_id=did,
        actor_id=owner.id,
        entity="Products",
        atomic=atomic,
        preview=preview,
        errors=errors,
        imported=imported,
        updated=updated,
        skipped=skipped,
    )
    if not preview and seen_skus and (imported > 0 or updated > 0):
        touched_skus = list(seen_skus)
        pid_list: Optional[List[int]] = None
        if len(touched_skus) <= 500:
            pid_list = [
                row[0]
                for row in db.query(Product.id)
                .filter(Product.distributor_id == did, Product.sku.in_(touched_skus))
                .all()
            ]
        sync_catalog_embeddings(db, did, product_ids=pid_list)
    return CSVImportResult(
        entity="Products",
        total_rows=total,
        imported_count=imported,
        updated_count=updated,
        skipped_count=skipped,
        preview=preview,
        mode=mode,
        rolled_back=False,
        preview_rows=preview_rows,
        errors=errors[:10],
    )

@router.post("/import/customers", response_model=CSVImportResult)
async def import_customers_csv(
    file: UploadFile = File(...),
    preview: bool = False,
    upsert: bool = False,
    atomic: bool = True,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors: List[str] = []
    preview_rows: List[Dict[str, Any]] = []
    imported = 0
    updated = 0
    skipped = 0
    total = 0
    seen_codes: set[str] = set()

    header_err = _validate_csv_headers(reader, {"code", "name", "phone"}, "Customers")
    if header_err:
        errors.append(header_err)
    else:
        if not preview:
            begin_immediate_write(db)
        for idx, row in enumerate(reader, start=2):
            total += 1
            code = (row.get("code") or "").strip()
            name = (row.get("name") or "").strip()
            phone = (row.get("phone") or "").strip()

            if not code or not name or not phone:
                errors.append(f"Row {idx}: Missing mandatory code, name, or phone.")
                skipped += 1
                continue

            if code in seen_codes:
                errors.append(f"Row {idx} ({code}): Duplicate customer code '{code}' inside uploaded CSV.")
                skipped += 1
                continue
            seen_codes.add(code)

            existing = db.query(Customer).filter(Customer.distributor_id == did, Customer.code == code).first()
            if existing and not upsert:
                skipped += 1
                if len(preview_rows) < 20:
                    preview_rows.append({"row": idx, "code": code, "name": name, "action": "SKIP_EXISTING"})
                continue

            try:
                limit_val = _parse_non_negative_decimal(row.get("credit_limit"), "credit_limit", "100000.00")
                bal_val = _parse_non_negative_decimal(row.get("outstanding_balance"), "outstanding_balance", "0.00")
                city_val = (row.get("city") or "Delhi").strip() or "Delhi"
                state_val = (row.get("state") or "Delhi").strip() or "Delhi"
                gstin_val = (row.get("gstin") or "").strip() or None
                tier_val = (row.get("tier") or "A").strip() or "A"
                if tier_val not in {"A", "B", "C"}:
                    raise ValueError(f"'tier' must be A, B, or C (got '{tier_val}').")
                terms_val = (row.get("payment_terms") or "15_days").strip() or "15_days"
                alias_val = (row.get("alias_names") or "").strip() or None

                if existing:
                    if not preview:
                        existing.name = name
                        existing.phone = phone
                        existing.gstin = gstin_val
                        existing.city = city_val
                        existing.state = state_val
                        existing.credit_limit = limit_val
                        existing.tier = tier_val
                        existing.payment_terms = terms_val
                        if alias_val is not None:
                            existing.alias_names = alias_val
                    updated += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "code": code, "name": name, "action": "UPDATE"})
                else:
                    if not preview:
                        cust = Customer(
                            distributor_id=did,
                            code=code,
                            name=name,
                            phone=phone,
                            gstin=gstin_val,
                            city=city_val,
                            state=state_val,
                            credit_limit=limit_val,
                            outstanding_balance=bal_val,
                            tier=tier_val,
                            payment_terms=terms_val,
                            alias_names=alias_val,
                        )
                        db.add(cust)
                    imported += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "code": code, "name": name, "action": "INSERT"})
            except Exception as e:
                errors.append(f"Row {idx} ({code}): {str(e)}")
                skipped += 1

    mode = _finalize_csv_transaction(
        db=db,
        distributor_id=did,
        actor_id=owner.id,
        entity="Customers",
        atomic=atomic,
        preview=preview,
        errors=errors,
        imported=imported,
        updated=updated,
        skipped=skipped,
    )
    return CSVImportResult(
        entity="Customers",
        total_rows=total,
        imported_count=imported,
        updated_count=updated,
        skipped_count=skipped,
        preview=preview,
        mode=mode,
        rolled_back=False,
        preview_rows=preview_rows,
        errors=errors[:10],
    )

@router.post("/import/inventory", response_model=CSVImportResult)
async def import_inventory_csv(
    file: UploadFile = File(...),
    preview: bool = False,
    upsert: bool = True,
    atomic: bool = True,
    owner: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db, scope="function"),
):
    did = owner.distributor_id
    reader = await _read_csv_upload(file)
    errors: List[str] = []
    preview_rows: List[Dict[str, Any]] = []
    imported = 0
    updated = 0
    skipped = 0
    total = 0
    seen_pairs: set[tuple[str, str]] = set()

    header_err = _validate_csv_headers(reader, {"product_sku", "warehouse_code", "on_hand"}, "Inventory")
    if header_err:
        errors.append(header_err)
    else:
        if not preview:
            begin_immediate_write(db)
        for idx, row in enumerate(reader, start=2):
            total += 1
            sku = (row.get("product_sku") or "").strip()
            wh_code = (row.get("warehouse_code") or "").strip()

            if not sku or not wh_code:
                errors.append(f"Row {idx}: Missing mandatory product_sku or warehouse_code.")
                skipped += 1
                continue

            pair = (sku, wh_code)
            if pair in seen_pairs:
                errors.append(f"Row {idx}: Duplicate ({sku}, {wh_code}) entry inside uploaded CSV.")
                skipped += 1
                continue
            seen_pairs.add(pair)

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

            try:
                on_hand = _parse_non_negative_int(row.get("on_hand"), "on_hand", default=0) or 0
                damaged = _parse_non_negative_int(row.get("damaged"), "damaged", default=0) or 0
                blocked = _parse_non_negative_int(row.get("blocked"), "blocked", default=0) or 0

                inv = db.query(Inventory).filter(
                    Inventory.distributor_id == did,
                    Inventory.product_id == prod.id,
                    Inventory.warehouse_id == wh.id
                ).first()

                if inv and not upsert:
                    skipped += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "sku": sku, "warehouse_code": wh_code, "action": "SKIP_EXISTING"})
                    continue

                reserved = inv.reserved if inv else 0
                validate_inventory_state(
                    on_hand,
                    reserved,
                    damaged,
                    blocked,
                    require_cover_reserved=True,
                    context=f"Row {idx} ({sku} @ {wh_code})",
                )

                if inv:
                    if not preview:
                        inv.on_hand = on_hand
                        inv.damaged = damaged
                        inv.blocked = blocked
                        inv.version += 1
                    updated += 1
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "sku": sku, "warehouse_code": wh_code, "on_hand": on_hand, "action": "UPDATE"})
                else:
                    if not preview:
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
                    if len(preview_rows) < 20:
                        preview_rows.append({"row": idx, "sku": sku, "warehouse_code": wh_code, "on_hand": on_hand, "action": "INSERT"})
            except (ValueError, InventoryInvariantError) as exc:
                errors.append(f"Row {idx} ({sku} @ {wh_code}): {str(exc)}")
                skipped += 1

    mode = _finalize_csv_transaction(
        db=db,
        distributor_id=did,
        actor_id=owner.id,
        entity="Inventory",
        atomic=atomic,
        preview=preview,
        errors=errors,
        imported=imported,
        updated=updated,
        skipped=skipped,
    )
    return CSVImportResult(
        entity="Inventory",
        total_rows=total,
        imported_count=imported,
        updated_count=updated,
        skipped_count=skipped,
        preview=preview,
        mode=mode,
        rolled_back=False,
        preview_rows=preview_rows,
        errors=errors[:10],
    )

# 3. Demo / Testing Helper Utilities (Explicitly guarded)
@router.post("/load-sample-catalog")
def load_sample_catalog(_owner: User = Depends(require_roles("owner")), db: Session = Depends(get_db, scope="function")):
    if settings.APP_ENV == "production" or (settings.APP_ENV != "test" and not settings.ALLOW_DEMO_SEED):
        raise HTTPException(status_code=403, detail="Demo seed is disabled in production.")
    seed_database()
    return {
        "success": True,
        "message": "Loaded 100 verified lighting SKUs, 20 Delhi NCR customers, and 3 godowns for testing."
    }

@router.post("/reset-to-empty")
def reset_database_to_empty(owner: User = Depends(require_roles("owner")), db: Session = Depends(get_db, scope="function")):
    if settings.APP_ENV == "production" or (settings.APP_ENV != "test" and not settings.ALLOW_DEMO_SEED):
        raise HTTPException(status_code=403, detail="Destructive demo reset is disabled in production.")
    did = owner.distributor_id
    # Safely clear transactional/catalog data for this tenant while preserving AuditLog & users
    order_ids_sq = db.query(Order.id).filter(Order.distributor_id == did)
    db.query(WhatsAppActionToken).filter(WhatsAppActionToken.distributor_id == did).delete(synchronize_session=False)
    db.query(IncidentReport).filter(IncidentReport.distributor_id == did).delete(synchronize_session=False)
    db.query(OrderSessionEvent).filter(OrderSessionEvent.distributor_id == did).delete(synchronize_session=False)
    db.query(LearnedAlias).filter(LearnedAlias.distributor_id == did).delete(synchronize_session=False)
    db.query(IntakeEvent).filter(IntakeEvent.distributor_id == did).delete(synchronize_session=False)
    db.query(OrderDraftRecord).filter(OrderDraftRecord.distributor_id == did).delete(synchronize_session=False)
    db.query(OrderItem).filter(OrderItem.order_id.in_(order_ids_sq)).delete(synchronize_session=False)
    db.query(TallyQueue).filter(TallyQueue.distributor_id == did).delete(synchronize_session=False)
    db.query(ApprovalRequest).filter(ApprovalRequest.distributor_id == did).delete(synchronize_session=False)
    db.query(Order).filter(Order.distributor_id == did).delete(synchronize_session=False)
    db.query(Inventory).filter(Inventory.distributor_id == did).delete(synchronize_session=False)
    db.query(ProductEmbedding).filter(ProductEmbedding.distributor_id == did).delete(synchronize_session=False)
    db.query(Product).filter(Product.distributor_id == did).delete(synchronize_session=False)
    invalidate_catalog_cache(did)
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
