from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.models.models import (
    Distributor,
    User,
    Warehouse,
    Customer,
    Product,
    Inventory,
    Order,
    ApprovalRequest,
    TallyQueue,
)

client = TestClient(app)


def _setup_tenant(code: str, credit_limit: Decimal, outstanding: Decimal, stock_on_hand: int):
    db = SessionLocal()
    try:
        dist = Distributor(code=code, name=f"{code} Name", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()

        op = User(
            distributor_id=dist.id,
            username="operator",
            full_name=f"{code} Operator",
            role="operator",
            pin_hash=hash_pin("1111"),
        )
        owner = User(
            distributor_id=dist.id,
            username="owner",
            full_name=f"{code} Owner",
            role="owner",
            pin_hash=hash_pin("9999"),
        )
        db.add_all([op, owner])
        wh = Warehouse(
            distributor_id=dist.id,
            code="WH-1",
            name=f"{code} Hub",
            city="Delhi",
            address="Delhi",
        )
        cust = Customer(
            distributor_id=dist.id,
            code="C-01",
            name=f"{code} Buyer",
            phone="9811111111",
            city="Delhi",
            state="Delhi",
            credit_limit=credit_limit,
            outstanding_balance=outstanding,
            tier="A",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku="SKU-240",
            brand="Philips",
            category="Panel Light",
            model_name="Panel 18W",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            base_price=Decimal("240.00"),
            gst_rate=Decimal("18.00"),
            reorder_level=5,
        )
        db.add_all([wh, cust, prod])
        db.flush()

        inv = Inventory(
            distributor_id=dist.id,
            warehouse_id=wh.id,
            product_id=prod.id,
            on_hand=stock_on_hand,
            reserved=0,
            damaged=0,
            blocked=0,
        )
        db.add(inv)
        db.commit()
        return {
            "dist_id": dist.id,
            "code": code,
            "wh_id": wh.id,
            "cust_id": cust.id,
            "prod_id": prod.id,
            "inv_id": inv.id,
            "op_id": op.id,
        }
    finally:
        db.close()


def _headers(code: str, username: str = "operator", pin: str = "1111") -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"username": username, "pin": pin, "distributor_code": code})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_server_authoritative_pricing_and_pack_validation():
    ctx = _setup_tenant("MF04-PRICE", Decimal("500000.00"), Decimal("0.00"), 100)
    hdrs = _headers(ctx["code"])

    # Client attempts severe price tampering (0.01 instead of 240.00, 0 GST)
    res = client.post(
        "/api/v1/orders",
        headers=hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [
                {
                    "product_id": ctx["prod_id"],
                    "quantity": 10,
                    "pack_units": "PCS",
                    "unit_price": "0.01",
                    "total_price": "0.10",
                    "gst_amount": "0.00",
                }
            ],
        },
    )
    assert res.status_code == 200, res.text
    order = res.json()
    assert Decimal(str(order["subtotal"])) == Decimal("2400.00")
    assert Decimal(str(order["gst_amount"])) == Decimal("432.00")
    assert Decimal(str(order["total_amount"])) == Decimal("2832.00")
    assert Decimal(str(order["items"][0]["unit_price"])) == Decimal("240.00")

    # Invalid pack_units must fail
    bad_pack = client.post(
        "/api/v1/orders",
        headers=hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 5, "pack_units": "PALLET"}],
        },
    )
    assert bad_pack.status_code == 400


def test_duplicate_sku_lines_aggregated_and_released():
    ctx = _setup_tenant("MF04-DUP", Decimal("500000.00"), Decimal("0.00"), 30)
    hdrs = _headers(ctx["code"])

    # Two lines of 20 pcs each = 40 pcs > 30 available -> MUST FAIL without reserving any stock
    res_fail = client.post(
        "/api/v1/orders",
        headers=hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [
                {"product_id": ctx["prod_id"], "quantity": 20, "pack_units": "PCS"},
                {"product_id": ctx["prod_id"], "quantity": 20, "pack_units": "PCS"},
            ],
        },
    )
    assert res_fail.status_code == 400
    assert "Insufficient available stock" in res_fail.text

    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.id == ctx["inv_id"]).first()
        assert inv.reserved == 0
    finally:
        db.close()

    # Duplicate lines within stock [10, 15] = 25 reserved, then cancelled -> 0 reserved
    res_ok = client.post(
        "/api/v1/orders",
        headers=hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [
                {"product_id": ctx["prod_id"], "quantity": 10, "pack_units": "PCS"},
                {"product_id": ctx["prod_id"], "quantity": 15, "pack_units": "PCS"},
            ],
        },
    )
    assert res_ok.status_code == 200, res_ok.text
    order_id = res_ok.json()["id"]

    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.id == ctx["inv_id"]).first()
        assert inv.reserved == 25
        assert inv.available_stock == 5
    finally:
        db.close()

    res_cancel = client.post(f"/api/v1/orders/{order_id}/cancel", headers=hdrs)
    assert res_cancel.status_code == 200
    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.id == ctx["inv_id"]).first()
        assert inv.reserved == 0
        assert inv.available_stock == 30
    finally:
        db.close()


def test_idempotency_replay_vs_payload_mismatch():
    ctx = _setup_tenant("MF04-IDEM", Decimal("500000.00"), Decimal("0.00"), 100)
    hdrs = _headers(ctx["code"])

    payload_1 = {
        "customer_id": ctx["cust_id"],
        "warehouse_id": ctx["wh_id"],
        "items": [{"product_id": ctx["prod_id"], "quantity": 10, "pack_units": "PCS"}],
        "idempotency_key": "idem-fp-key-001",
    }
    r1 = client.post("/api/v1/orders", headers=hdrs, json=payload_1)
    assert r1.status_code == 200, r1.text

    # Exact replay succeeds and returns same order
    r2 = client.post("/api/v1/orders", headers=hdrs, json=payload_1)
    assert r2.status_code == 200, r2.text
    assert r2.json()["id"] == r1.json()["id"]

    # Same key with altered quantity -> 409 Conflict
    payload_diff = {
        "customer_id": ctx["cust_id"],
        "warehouse_id": ctx["wh_id"],
        "items": [{"product_id": ctx["prod_id"], "quantity": 15, "pack_units": "PCS"}],
        "idempotency_key": "idem-fp-key-001",
    }
    r3 = client.post("/api/v1/orders", headers=hdrs, json=payload_diff)
    assert r3.status_code == 409


def test_concurrent_orders_cannot_oversell_or_double_confirm_credit():
    # Case A: Concurrent stock race (25 available, 2 parallel orders of 20 pcs each)
    ctx_stock = _setup_tenant("MF04-RACE-STK", Decimal("500000.00"), Decimal("0.00"), 25)
    hdrs_stock = _headers(ctx_stock["code"])

    def place_stock_order(idx: int):
        return client.post(
            "/api/v1/orders",
            headers=hdrs_stock,
            json={
                "customer_id": ctx_stock["cust_id"],
                "warehouse_id": ctx_stock["wh_id"],
                "items": [{"product_id": ctx_stock["prod_id"], "quantity": 20, "pack_units": "PCS"}],
                "idempotency_key": f"race-stk-{idx}",
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(place_stock_order, [1, 2]))

    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 400] or statuses == [200, 409]
    db = SessionLocal()
    try:
        inv = db.query(Inventory).filter(Inventory.id == ctx_stock["inv_id"]).first()
        assert inv.reserved == 20
        assert inv.available_stock == 5
    finally:
        db.close()

    # Case B: Concurrent credit limit race
    # Each order of 50 pcs costs 50 * 240 * 1.18 = 14,160. Credit limit = 20,000.
    # At most ONE order may be CONFIRMED; the second MUST become PENDING_APPROVAL!
    ctx_cred = _setup_tenant("MF04-RACE-CRD", Decimal("20000.00"), Decimal("0.00"), 500)
    hdrs_cred = _headers(ctx_cred["code"])

    def place_credit_order(idx: int):
        return client.post(
            "/api/v1/orders",
            headers=hdrs_cred,
            json={
                "customer_id": ctx_cred["cust_id"],
                "warehouse_id": ctx_cred["wh_id"],
                "items": [{"product_id": ctx_cred["prod_id"], "quantity": 50, "pack_units": "PCS"}],
                "idempotency_key": f"race-crd-{idx}",
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        cred_results = list(pool.map(place_credit_order, [1, 2]))

    assert all(r.status_code == 200 for r in cred_results)
    order_statuses = sorted(r.json()["status"] for r in cred_results)
    assert order_statuses == ["CONFIRMED", "PENDING_APPROVAL"]
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter(Customer.id == ctx_cred["cust_id"]).first()
        assert cust.outstanding_balance == Decimal("14160.00")
        assert cust.outstanding_balance <= cust.credit_limit
    finally:
        db.close()


def test_stale_approval_revalidation():
    ctx = _setup_tenant("MF04-STALE-APR", Decimal("10000.00"), Decimal("8000.00"), 100)
    op_hdrs = _headers(ctx["code"], "operator", "1111")
    owner_hdrs = _headers(ctx["code"], "owner", "9999")

    # Order 1 breaches credit -> PENDING_APPROVAL
    res_o1 = client.post(
        "/api/v1/orders",
        headers=op_hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 20, "pack_units": "PCS"}],
        },
    )
    assert res_o1.status_code == 200
    o1 = res_o1.json()
    assert o1["status"] == "PENDING_APPROVAL"

    approvals = client.get("/api/v1/approvals?status=PENDING", headers=owner_hdrs).json()
    appr1 = next(a for a in approvals if a["order_id"] == o1["id"])

    # Meanwhile, customer outstanding increases or stock becomes damaged before owner approves
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter(Customer.id == ctx["cust_id"]).first()
        cust.outstanding_balance = Decimal("9500.00")
        db.commit()
    finally:
        db.close()

    res_stale_cred = client.post(
        "/api/v1/approvals/action",
        headers=owner_hdrs,
        json={"approval_id": appr1["id"], "action": "APPROVE", "owner_pin": "9999"},
    )
    assert res_stale_cred.status_code == 409
    assert "Stale approval snapshot" in res_stale_cred.json()["detail"]

    # Reject cleans up reservation cleanly
    res_rej = client.post(
        "/api/v1/approvals/action",
        headers=owner_hdrs,
        json={"approval_id": appr1["id"], "action": "REJECT", "owner_pin": "9999", "notes": "Stale exposure"},
    )
    assert res_rej.status_code == 200
    assert res_rej.json()["order_status"] == "CANCELLED"

    # Now test stale stock check: create approval, damage inventory so physical < reserved, verify 409
    res_o2 = client.post(
        "/api/v1/orders",
        headers=op_hdrs,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 10, "pack_units": "PCS"}],
        },
    )
    assert res_o2.status_code == 200
    o2 = res_o2.json()
    approvals2 = client.get("/api/v1/approvals?status=PENDING", headers=owner_hdrs).json()
    appr2 = next(a for a in approvals2 if a["order_id"] == o2["id"])

    res_dmg = client.post(
        "/api/v1/inventory/adjust",
        headers=owner_hdrs,
        json={"product_id": ctx["prod_id"], "warehouse_id": ctx["wh_id"], "damaged_delta": 95},
    )
    assert res_dmg.status_code == 200

    res_stale_stk = client.post(
        "/api/v1/approvals/action",
        headers=owner_hdrs,
        json={"approval_id": appr2["id"], "action": "APPROVE", "owner_pin": "9999"},
    )
    assert res_stale_stk.status_code == 409
    assert "Stale approval" in res_stale_stk.json()["detail"]
