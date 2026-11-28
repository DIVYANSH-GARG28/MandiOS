import io
from decimal import Decimal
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


def _create_tenant_fixture(db, code: str, name: str):
    dist = Distributor(code=code, name=name, city="Delhi", state="Delhi")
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
    acc = User(
        distributor_id=dist.id,
        username="accountant",
        full_name=f"{code} Accountant",
        role="accountant",
        pin_hash=hash_pin("2222"),
    )
    db.add_all([op, owner, acc])
    db.flush()

    wh = Warehouse(
        distributor_id=dist.id,
        code="MAIN-GODOWN",
        name=f"{code} Bawana Hub",
        city="Delhi",
        address=f"{code} Industrial Area",
    )
    cust = Customer(
        distributor_id=dist.id,
        code="CUST-001",
        name=f"{code} Traders",
        phone="9810000001",
        city="Delhi",
        state="Delhi",
        credit_limit=Decimal("50000.00"),
        outstanding_balance=Decimal("1000.00"),
        tier="A",
        payment_terms="15_days",
        alias_names=f"{code.lower()} traders",
    )
    prod = Product(
        distributor_id=dist.id,
        sku="SHARED-SKU-18W",
        brand="Philips",
        category="Panel Light",
        model_name=f"{code} 18W Panel",
        wattage=18,
        color_cct="Cool White",
        pack_size=20,
        base_price=Decimal("250.00"),
        gst_rate=Decimal("18.00"),
        reorder_level=10,
        aliases=f"{code.lower()} panel, 18w panel",
    )
    db.add_all([wh, cust, prod])
    db.flush()

    inv = Inventory(
        distributor_id=dist.id,
        warehouse_id=wh.id,
        product_id=prod.id,
        on_hand=200,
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
    }


def _tenant_headers(code: str, username: str, pin: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"username": username, "pin": pin, "distributor_code": code},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _order_item(prod_id: int, qty: int, unit_price: float = 250.0) -> dict:
    total = round(qty * unit_price, 2)
    gst = round(total * 0.18, 2)
    return {
        "product_id": prod_id,
        "quantity": qty,
        "unit_price": unit_price,
        "total_price": total,
        "gst_amount": gst,
    }


def test_multi_tenant_same_codes_and_strict_isolation():
    db = SessionLocal()
    try:
        t_a = _create_tenant_fixture(db, "MF03-TENANT-A", "Tenant A Electricals")
        t_b = _create_tenant_fixture(db, "MF03-TENANT-B", "Tenant B Electricals")

        b_headers_op = _tenant_headers("MF03-TENANT-B", "operator", "1111")
        a_headers_op = _tenant_headers("MF03-TENANT-A", "operator", "1111")
        a_headers_owner = _tenant_headers("MF03-TENANT-A", "owner", "9999")
        a_headers_acc = _tenant_headers("MF03-TENANT-A", "accountant", "2222")

        # Tenant B over-credit order -> PENDING_APPROVAL (190 * 250 * 1.18 = 56,050 > 49k available credit)
        res_b_order = client.post(
            "/api/v1/orders",
            headers=b_headers_op,
            json={
                "customer_id": t_b["cust_id"],
                "warehouse_id": t_b["wh_id"],
                "items": [_order_item(t_b["prod_id"], 190)],
                "voice_transcript": "Tenant B approval test",
                "idempotency_key": "shared-idem-key-1",
            },
        )
        assert res_b_order.status_code == 200, res_b_order.text
        b_order = res_b_order.json()
        assert b_order["status"] == "PENDING_APPROVAL"
        b_approval = db.query(ApprovalRequest).filter(ApprovalRequest.order_id == b_order["id"]).first()
        assert b_approval is not None

        # Tenant B routine confirmed order -> creates TallyQueue entry
        res_b_conf = client.post(
            "/api/v1/orders",
            headers=b_headers_op,
            json={
                "customer_id": t_b["cust_id"],
                "warehouse_id": t_b["wh_id"],
                "items": [_order_item(t_b["prod_id"], 10)],
                "voice_transcript": "Tenant B confirmed order",
                "idempotency_key": "shared-idem-key-2",
            },
        )
        assert res_b_conf.status_code == 200, res_b_conf.text
        b_conf = res_b_conf.json()
        assert b_conf["status"] == "CONFIRMED"
        b_tally = db.query(TallyQueue).filter(TallyQueue.order_id == b_conf["id"]).first()
        assert b_tally is not None

        # Same idempotency_key works cleanly for Tenant A without collision
        res_a_conf = client.post(
            "/api/v1/orders",
            headers=a_headers_op,
            json={
                "customer_id": t_a["cust_id"],
                "warehouse_id": t_a["wh_id"],
                "items": [_order_item(t_a["prod_id"], 5)],
                "voice_transcript": "Tenant A confirmed order",
                "idempotency_key": "shared-idem-key-2",
            },
        )
        assert res_a_conf.status_code == 200, res_a_conf.text
        a_conf = res_a_conf.json()
        assert a_conf["id"] != b_conf["id"]

        # Verify Tenant A reads NEVER return Tenant B records
        assert [p["id"] for p in client.get("/api/v1/inventory/products", headers=a_headers_op).json()] == [t_a["prod_id"]]
        assert [c["id"] for c in client.get("/api/v1/customers", headers=a_headers_op).json()] == [t_a["cust_id"]]
        assert [i["id"] for i in client.get("/api/v1/inventory", headers=a_headers_op).json()] == [t_a["inv_id"]]
        assert [o["id"] for o in client.get("/api/v1/orders", headers=a_headers_op).json()] == [a_conf["id"]]
        assert client.get("/api/v1/approvals", headers=a_headers_owner).json() == []
        a_tally_rows = client.get("/api/v1/tally/queue", headers=a_headers_acc).json()
        assert [row["order_id"] for row in a_tally_rows] == [a_conf["id"]]
        assert client.get("/api/v1/tally/reconciliation", headers=a_headers_acc).json()["total_queued"] == 1
        assert client.get("/api/v1/dashboard/stats", headers=a_headers_op).json()["total_orders_count"] == 1
        assert [w["id"] for w in client.get("/api/v1/settings/warehouses", headers=a_headers_op).json()] == [t_a["wh_id"]]
        assert len(client.get("/api/v1/settings/users", headers=a_headers_op).json()) == 3
        assert client.get("/api/v1/onboarding/status", headers=a_headers_op).json()["products_count"] == 1

        # Cross-tenant reads & mutations MUST be denied and leave Tenant B unchanged
        assert client.get(f"/api/v1/orders/{b_conf['id']}", headers=a_headers_op).status_code == 404
        assert client.post(f"/api/v1/orders/{b_conf['id']}/cancel", headers=a_headers_owner).status_code == 400
        assert client.get(f"/api/v1/customers/{t_b['cust_id']}", headers=a_headers_op).status_code == 404

        res_cross_inv = client.post(
            "/api/v1/inventory/adjust",
            headers=a_headers_owner,
            json={"product_id": t_b["prod_id"], "warehouse_id": t_b["wh_id"], "on_hand_delta": -50},
        )
        assert res_cross_inv.status_code == 404

        res_cross_confirm = client.post(
            "/api/v1/orders",
            headers=a_headers_op,
            json={
                "customer_id": t_a["cust_id"],
                "warehouse_id": t_b["wh_id"],
                "items": [_order_item(t_a["prod_id"], 1)],
            },
        )
        assert res_cross_confirm.status_code == 400

        res_cross_appr = client.post(
            "/api/v1/approvals/action",
            headers=a_headers_owner,
            json={"approval_id": b_approval.id, "action": "APPROVE", "owner_pin": "9999", "notes": "cross tenant"},
        )
        assert res_cross_appr.status_code == 404

        res_cross_tally = client.post(
            "/api/v1/tally/sync",
            headers=a_headers_acc,
            json={"queue_id": b_tally.id, "simulate_failure": False},
        )
        assert res_cross_tally.status_code == 404

        # Cross-tenant voice process must NOT resolve Tenant B entities
        res_cross_voice = client.post(
            "/api/v1/voice/process",
            headers=a_headers_op,
            json={"text": "MF03-TENANT-B Traders ke liye 10 MF03-TENANT-B 18W Panel"},
        )
        assert res_cross_voice.status_code == 200, res_cross_voice.text
        vp = res_cross_voice.json()
        draft = vp["draft"]
        assert draft["customer_id"] != t_b["cust_id"]
        assert all(it.get("product_id") != t_b["prod_id"] for it in draft["items"])

        # CSV import in Tenant A scopes uniqueness & inserts cleanly to Tenant A
        csv_bytes = io.BytesIO(
            b"sku,brand,category,model_name,base_price\n"
            b"SHARED-SKU-18W,Philips,Panel,Dup,250\n"
            b"TENANT-A-ONLY,Havells,Batten,A-Only,300\n"
        )
        res_csv = client.post(
            "/api/v1/onboarding/import/products",
            headers=a_headers_owner,
            files={"file": ("products.csv", csv_bytes, "text/csv")},
        )
        assert res_csv.status_code == 200
        assert res_csv.json()["imported_count"] == 1
        assert db.query(Product).filter(Product.distributor_id == t_b["dist_id"]).count() == 1

        # Tenant A reset-to-empty must NOT wipe Tenant B data
        res_reset = client.post("/api/v1/onboarding/reset-to-empty", headers=a_headers_owner)
        assert res_reset.status_code == 200
        db.expire_all()
        assert db.query(Order).filter(Order.distributor_id == t_a["dist_id"]).count() == 0
        assert db.query(Order).filter(Order.distributor_id == t_b["dist_id"]).count() == 2
        assert db.query(Product).filter(Product.distributor_id == t_b["dist_id"]).count() == 1
        assert db.query(Inventory).filter(Inventory.distributor_id == t_b["dist_id"]).first().on_hand == 200
        assert db.query(ApprovalRequest).filter(ApprovalRequest.id == b_approval.id).first().status == "PENDING"
        assert db.query(TallyQueue).filter(TallyQueue.id == b_tally.id).first().status == "PENDING"
    finally:
        db.close()
