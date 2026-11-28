from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.models.models import ApprovalRequest, AuditLog, Customer, Distributor, Inventory, Product, User, Warehouse
from tests.conftest import login_headers

client = TestClient(app)


def _setup_policy_tenant(code: str):
    db = SessionLocal()
    try:
        dist = Distributor(code=code, name=f"{code} Name", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()

        op = User(distributor_id=dist.id, username="operator", full_name="Op", role="operator", pin_hash=hash_pin("1111"))
        owner = User(distributor_id=dist.id, username="owner", full_name="Owner", role="owner", pin_hash=hash_pin("9999"))
        acc = User(distributor_id=dist.id, username="accountant", full_name="Acc", role="accountant", pin_hash=hash_pin("5678"))
        wh = Warehouse(distributor_id=dist.id, code="BAWANA", name="Bawana Hub", city="Delhi", address="Delhi")
        cust_a = Customer(
            distributor_id=dist.id,
            code="C-A",
            name="Alpha Traders",
            phone="9810001001",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("500000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        cust_c = Customer(
            distributor_id=dist.id,
            code="C-C",
            name="Chandan Works",
            phone="9810001002",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("500000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="C",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku="PHIL-18W-CW-PNL",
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
        db.add_all([op, owner, acc, wh, cust_a, cust_c, prod])
        db.flush()
        db.add(Inventory(distributor_id=dist.id, warehouse_id=wh.id, product_id=prod.id, on_hand=500, reserved=0, damaged=0, blocked=0))
        db.commit()
        return {"code": code, "dist_id": dist.id, "wh_id": wh.id, "cust_a": cust_a.id, "cust_c": cust_c.id, "prod_id": prod.id}
    finally:
        db.close()


def _tenant_hdrs(code: str, username: str, pin: str):
    r = client.post("/api/v1/auth/login", json={"username": username, "pin": pin, "distributor_code": code})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_three_way_risk_routing_rbac_and_policy_audit():
    ctx = _setup_policy_tenant("MF09-POLICY")
    op_h = _tenant_hdrs(ctx["code"], "operator", "1111")
    acc_h = _tenant_hdrs(ctx["code"], "accountant", "5678")
    owner_h = _tenant_hdrs(ctx["code"], "owner", "9999")

    # 1. Routine Tier A order within cap -> LOW_RISK_ROUTINE
    r_routine = client.post(
        "/api/v1/voice/process",
        headers=op_h,
        json={"text": "Alpha Traders ke liye 10 Philips 18W cool white panel"},
    )
    assert r_routine.status_code == 200
    assert r_routine.json()["risk_tier"] == "LOW_RISK_ROUTINE"
    assert r_routine.json()["requires_approval"] is False

    # 2. Tier C customer even within credit limit -> HIGH_RISK_EXCEPTION
    r_tier_c = client.post(
        "/api/v1/voice/process",
        headers=op_h,
        json={"text": "Chandan Works ke liye 5 Philips 18W cool white panel"},
    )
    assert r_tier_c.status_code == 200
    assert r_tier_c.json()["risk_tier"] == "HIGH_RISK_EXCEPTION"
    assert r_tier_c.json()["requires_approval"] is True

    # Spoken confirmation alone still enters REVIEW and NEVER auto-commits or bypasses approval!
    r_rev = client.post(
        "/api/v1/voice/process",
        headers=op_h,
        json={"text": "Haan confirm karo", "draft_id": r_tier_c.json()["draft"]["draft_id"]},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["step"] == "REVIEW"
    assert r_rev.json()["requires_approval"] is True
    assert client.get("/api/v1/orders", headers=op_h).json() == []

    # 3. Unauthorized role rule edits rejected (403)
    rule_payload = {
        "routine_max_order_amount": 5000.0,
        "allowed_routine_tiers": "A",
        "credit_breach_requires_approval": True,
        "max_discount_pct": 5.0,
        "allow_partial_fulfillment": True,
        "approval_expiry_hours": 12,
        "max_stock_age_hours": 168,
    }
    assert client.put("/api/v1/settings/business-rules", headers=op_h, json=rule_payload).status_code == 403
    assert client.put("/api/v1/settings/business-rules", headers=acc_h, json=rule_payload).status_code == 403

    # 4. Create pending approval order for Tier C under policy v1
    r_ord = client.post(
        "/api/v1/orders",
        headers=op_h,
        json={
            "customer_id": ctx["cust_c"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 5, "pack_units": "PCS"}],
        },
    )
    assert r_ord.status_code == 200
    ord_data = r_ord.json()
    assert ord_data["status"] == "PENDING_APPROVAL"
    apprs = client.get("/api/v1/approvals?status=PENDING", headers=owner_h).json()
    appr_id = next(a["id"] for a in apprs if a["order_id"] == ord_data["id"])

    # 5. Owner lowers routine cap to 5,000 -> policy v2 & audited; prior approval becomes stale!
    r_upd = client.put("/api/v1/settings/business-rules", headers=owner_h, json=rule_payload)
    assert r_upd.status_code == 200
    assert r_upd.json()["version"] == 2

    db = SessionLocal()
    try:
        policy_audits = db.query(AuditLog).filter(
            AuditLog.distributor_id == ctx["dist_id"],
            AuditLog.entity_type == "POLICY",
            AuditLog.action == "BUSINESS_RULES_UPDATED",
        ).all()
        assert len(policy_audits) == 1
    finally:
        db.close()

    # Approving v1 request under v2 policy fails with 409 Stale policy!
    r_stale_pol = client.post(
        "/api/v1/approvals/action",
        headers=owner_h,
        json={"approval_id": appr_id, "action": "APPROVE", "owner_pin": "9999"},
    )
    assert r_stale_pol.status_code == 409
    assert "business policy changed" in r_stale_pol.json()["detail"]

    # Order > new routine cap 5,000 (25 * 240 * 1.18 = 7,080 > 5,000) for Tier A also routes to PENDING_APPROVAL!
    r_high = client.post(
        "/api/v1/orders",
        headers=op_h,
        json={
            "customer_id": ctx["cust_a"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 25, "pack_units": "PCS"}],
        },
    )
    assert r_high.status_code == 200
    assert r_high.json()["status"] == "PENDING_APPROVAL"

    # Expired approval window rejected (409)
    apprs2 = client.get("/api/v1/approvals?status=PENDING", headers=owner_h).json()
    high_appr = next(a for a in apprs2 if a["order_id"] == r_high.json()["id"])
    db = SessionLocal()
    try:
        rec = db.query(ApprovalRequest).filter(ApprovalRequest.id == high_appr["id"]).first()
        rec.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        db.commit()
    finally:
        db.close()

    r_exp = client.post(
        "/api/v1/approvals/action",
        headers=owner_h,
        json={"approval_id": high_appr["id"], "action": "APPROVE", "owner_pin": "9999"},
    )
    assert r_exp.status_code == 409
    assert "expired" in r_exp.json()["detail"]
