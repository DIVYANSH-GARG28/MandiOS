import io
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.main import app
from app.models.models import AuditLog, Customer, Inventory, Product, Warehouse
from app.seed_data import seed_database
from tests.conftest import login_headers

client = TestClient(app)


def _csv_upload(name: str, body: str) -> dict:
    return {"file": (name, io.BytesIO(body.encode("utf-8")), "text/csv")}


def test_mr02_inventory_csv_rejects_negative_and_non_integer():
    seed_database()
    headers = login_headers(client, "owner", "9999")
    db = SessionLocal()
    try:
        prod = db.query(Product).filter(Product.distributor_id == 1).first()
        wh = db.query(Warehouse).filter(Warehouse.distributor_id == 1).first()
        inv_before = (
            db.query(Inventory)
            .filter(
                Inventory.distributor_id == 1,
                Inventory.product_id == prod.id,
                Inventory.warehouse_id == wh.id,
            )
            .first()
        )
        orig_on_hand = inv_before.on_hand
    finally:
        db.close()

    neg_csv = f"product_sku,warehouse_code,on_hand,damaged,blocked\n{prod.sku},{wh.code},-10,0,0\n"
    res = client.post(
        "/api/v1/onboarding/import/inventory",
        headers=headers,
        files=_csv_upload("inv_neg.csv", neg_csv),
    )
    assert res.status_code == 400
    assert "negative" in res.json()["detail"].lower()

    float_csv = f"product_sku,warehouse_code,on_hand,damaged,blocked\n{prod.sku},{wh.code},12.5,0,0\n"
    res2 = client.post(
        "/api/v1/onboarding/import/inventory",
        headers=headers,
        files=_csv_upload("inv_float.csv", float_csv),
    )
    assert res2.status_code == 400
    assert "integer" in res2.json()["detail"].lower()

    db = SessionLocal()
    try:
        inv_after = (
            db.query(Inventory)
            .filter(
                Inventory.distributor_id == 1,
                Inventory.product_id == prod.id,
                Inventory.warehouse_id == wh.id,
            )
            .first()
        )
        assert inv_after.on_hand == orig_on_hand
    finally:
        db.close()


def test_mr02_inventory_csv_mixed_valid_invalid_rolls_back_atomically():
    seed_database()
    headers = login_headers(client, "owner", "9999")
    db = SessionLocal()
    try:
        prod = db.query(Product).filter(Product.distributor_id == 1).first()
        wh = db.query(Warehouse).filter(Warehouse.distributor_id == 1).first()
        inv_before = (
            db.query(Inventory)
            .filter(
                Inventory.distributor_id == 1,
                Inventory.product_id == prod.id,
                Inventory.warehouse_id == wh.id,
            )
            .first()
        )
        orig_on_hand = inv_before.on_hand
    finally:
        db.close()

    mixed_csv = (
        "product_sku,warehouse_code,on_hand,damaged,blocked\n"
        f"{prod.sku},{wh.code},{orig_on_hand + 777},0,0\n"
        f"UNKNOWN-SKU-999,{wh.code},50,0,0\n"
    )
    res = client.post(
        "/api/v1/onboarding/import/inventory",
        headers=headers,
        files=_csv_upload("inv_mixed.csv", mixed_csv),
    )
    assert res.status_code == 400
    assert "0 rows committed" in res.json()["detail"]

    db = SessionLocal()
    try:
        inv_after = (
            db.query(Inventory)
            .filter(
                Inventory.distributor_id == 1,
                Inventory.product_id == prod.id,
                Inventory.warehouse_id == wh.id,
            )
            .first()
        )
        assert inv_after.on_hand == orig_on_hand
    finally:
        db.close()


def test_mr02_inventory_csv_rejects_on_hand_below_reserved_plus_damaged_plus_blocked():
    seed_database()
    headers = login_headers(client, "owner", "9999")
    db = SessionLocal()
    inv_id = None
    orig_vals = None
    try:
        inv = db.query(Inventory).filter(Inventory.distributor_id == 1, Inventory.reserved > 0).first()
        if not inv:
            inv = db.query(Inventory).filter(Inventory.distributor_id == 1).first()
            inv_id = inv.id
            orig_vals = (inv.on_hand, inv.reserved, inv.damaged, inv.blocked)
            inv.reserved = 10
            inv.on_hand = max(inv.on_hand, 50)
            db.commit()
            db.refresh(inv)
        sku = inv.product.sku
        wh_code = inv.warehouse.code
        orig_on_hand = inv.on_hand
        reserved = inv.reserved
    finally:
        db.close()

    try:
        invalid_csv = (
            "product_sku,warehouse_code,on_hand,damaged,blocked\n"
            f"{sku},{wh_code},{max(0, reserved - 1)},0,0\n"
        )
        res = client.post(
            "/api/v1/onboarding/import/inventory",
            headers=headers,
            files=_csv_upload("inv_commit_violation.csv", invalid_csv),
        )
        assert res.status_code == 400

        db2 = SessionLocal()
        try:
            inv_after = db2.query(Inventory).filter(Inventory.id == inv.id).first()
            assert inv_after.on_hand == orig_on_hand
        finally:
            db2.close()
    finally:
        if inv_id is not None and orig_vals is not None:
            db_restore = SessionLocal()
            try:
                row = db_restore.query(Inventory).filter(Inventory.id == inv_id).first()
                if row:
                    row.on_hand, row.reserved, row.damaged, row.blocked = orig_vals
                    db_restore.commit()
            finally:
                db_restore.close()


def test_mr02_product_and_customer_csv_atomic_rollback_and_partial_opt_in():
    seed_database()
    headers = login_headers(client, "owner", "9999")

    bad_products = (
        "sku,brand,category,model_name,wattage,color_cct,pack_size,base_price,gst_rate,reorder_level\n"
        "MR02-PROD-GOOD,Havells,Panel,MR02 Good Panel,18,Cool White,20,250.00,18.00,10\n"
        "MR02-PROD-BAD,Havells,Panel,MR02 Bad Panel,18,Cool White,20,-99.00,18.00,10\n"
    )
    res_prev = client.post(
        "/api/v1/onboarding/import/products?preview=true",
        headers=headers,
        files=_csv_upload("prod_prev.csv", bad_products),
    )
    assert res_prev.status_code == 200
    assert res_prev.json()["preview"] is True
    assert len(res_prev.json()["errors"]) == 1

    res_atomic = client.post(
        "/api/v1/onboarding/import/products",
        headers=headers,
        files=_csv_upload("prod_atomic.csv", bad_products),
    )
    assert res_atomic.status_code == 400

    db = SessionLocal()
    try:
        assert db.query(Product).filter(Product.sku == "MR02-PROD-GOOD").first() is None
    finally:
        db.close()

    res_partial = client.post(
        "/api/v1/onboarding/import/products?atomic=false",
        headers=headers,
        files=_csv_upload("prod_partial.csv", bad_products),
    )
    assert res_partial.status_code == 200
    data_partial = res_partial.json()
    assert data_partial["mode"] == "partial"
    assert data_partial["imported_count"] == 1
    assert len(data_partial["errors"]) == 1

    bad_customers = (
        "code,name,phone,gstin,city,state,credit_limit,outstanding_balance,tier,payment_terms\n"
        "MR02-CUST-GOOD,Sharma Lights,9999888877,,Delhi,Delhi,50000,0,A,15_days\n"
        "MR02-CUST-BAD,Bad Tier Customer,9999888866,,Delhi,Delhi,-100,0,A,15_days\n"
    )
    res_cust = client.post(
        "/api/v1/onboarding/import/customers",
        headers=headers,
        files=_csv_upload("cust_atomic.csv", bad_customers),
    )
    assert res_cust.status_code == 400

    db = SessionLocal()
    try:
        assert db.query(Product).filter(Product.sku == "MR02-PROD-GOOD").first() is not None
        assert db.query(Customer).filter(Customer.code == "MR02-CUST-GOOD").first() is None
        audit = db.query(AuditLog).filter(AuditLog.action == "CSV_PARTIAL_IMPORT").first()
        assert audit is not None
    finally:
        db.close()


def test_mr02_manual_inventory_adjust_rejects_negative_and_overcommitment():
    seed_database()
    headers = login_headers(client, "owner", "9999")
    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.distributor_id == 1).first()
        orig_vals = (inv.on_hand, inv.reserved, inv.damaged, inv.blocked, inv.version)
        inv.on_hand = 20
        inv.reserved = 8
        inv.damaged = 2
        inv.blocked = 0
        db.commit()
        db.refresh(inv)
        pid = inv.product_id
        wid = inv.warehouse_id
        inv_id = inv.id
    finally:
        db.close()

    try:
        # Dropping on_hand by 15 -> 5 < reserved(8) + damaged(2) = 10 -> HTTP 400
        res_over = client.post(
            "/api/v1/inventory/adjust",
            headers=headers,
            json={"product_id": pid, "warehouse_id": wid, "on_hand_delta": -15},
        )
        assert res_over.status_code == 400

        # Raising damaged above physical on_hand -> damaged 22 > on_hand(20) -> HTTP 400
        res_dmg = client.post(
            "/api/v1/inventory/adjust",
            headers=headers,
            json={"product_id": pid, "warehouse_id": wid, "damaged_delta": 20},
        )
        assert res_dmg.status_code == 400

        # Reducing damaged below 0 -> HTTP 400 (no silent clamping to 0)
        res_neg_dmg = client.post(
            "/api/v1/inventory/adjust",
            headers=headers,
            json={"product_id": pid, "warehouse_id": wid, "damaged_delta": -5},
        )
        assert res_neg_dmg.status_code == 400

        # Valid adjustment still succeeds
        res_ok = client.post(
            "/api/v1/inventory/adjust",
            headers=headers,
            json={"product_id": pid, "warehouse_id": wid, "on_hand_delta": 5},
        )
        assert res_ok.status_code == 200
        assert res_ok.json()["on_hand"] == 25
        assert res_ok.json()["available_stock"] == 15

        db2 = SessionLocal()
        try:
            inv_after = db2.query(Inventory).filter(Inventory.id == inv_id).first()
            assert inv_after.on_hand == 25
            assert inv_after.damaged == 2
        finally:
            db2.close()
    finally:
        db_restore = SessionLocal()
        try:
            row = db_restore.query(Inventory).filter(Inventory.id == inv_id).first()
            if row:
                row.on_hand, row.reserved, row.damaged, row.blocked, row.version = orig_vals
                db_restore.commit()
        finally:
            db_restore.close()


def test_mr02_db_check_constraint_blocks_raw_negative_stock():
    seed_database()
    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.distributor_id == 1).first()
        with pytest.raises(IntegrityError):
            db.execute(
                text("UPDATE inventory SET on_hand = -5 WHERE id = :id"),
                {"id": inv.id},
            )
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_mr02_alembic_migration_upgrade_and_dirty_row_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    clean_db = tmp_path / "alembic_clean.db"
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{clean_db}")
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{clean_db}")

    command.upgrade(cfg, "head")

    eng = create_engine(f"sqlite:///{clean_db}")
    with eng.connect() as conn:
        ddl = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='inventory'")
        ).scalar()
        assert ddl is not None
        assert "ck_inventory_on_hand_nonneg" in ddl
        assert "ck_inventory_damaged_blocked_within_on_hand" in ddl

    dirty_db = tmp_path / "alembic_dirty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{dirty_db}")
    cfg_dirty = Config(str(alembic_ini))
    cfg_dirty.set_main_option("sqlalchemy.url", f"sqlite:///{dirty_db}")
    command.upgrade(cfg_dirty, "0b7c4d5e6f8a")

    eng_dirty = create_engine(f"sqlite:///{dirty_db}")
    with eng_dirty.begin() as conn:
        conn.execute(text("INSERT INTO distributors (id, name, code) VALUES (99, 'DirtyDist', 'DIRTY99')"))
        conn.execute(
            text(
                "INSERT INTO warehouses (id, distributor_id, name, code, address) "
                "VALUES (99, 99, 'Main', 'MAIN99', 'Delhi')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO products (id, distributor_id, sku, brand, category, model_name, unit, pack_size, base_price, gst_rate, reorder_level, is_active) "
                "VALUES (99, 99, 'S99', 'B1', 'Panel', 'M1', 'PCS', 20, 100.0, 18.0, 10, 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO inventory (distributor_id, warehouse_id, product_id, on_hand, reserved, damaged, blocked, version) "
                "VALUES (99, 99, 99, -2, 0, 0, 0, 1)"
            )
        )

    with pytest.raises(RuntimeError, match="Cannot apply inventory CHECK constraints cleanly"):
        command.upgrade(cfg_dirty, "head")
