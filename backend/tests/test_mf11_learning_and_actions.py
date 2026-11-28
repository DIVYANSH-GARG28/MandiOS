from datetime import timedelta
from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.models.models import Customer, Distributor, Inventory, LearnedAlias, Product, User, Warehouse, WhatsAppActionToken
from app.services.catalog_matcher import CatalogMatcher
from app.services.whatsapp_outbound_service import (
    ActionTokenError,
    build_clarification_whatsapp_notification,
    consume_whatsapp_action_token,
    issue_whatsapp_action_token,
)
client = TestClient(app)


def _tenant_hdrs(code: str, username: str, pin: str):
    r = client.post("/api/v1/auth/login", json={"username": username, "pin": pin, "distributor_code": code})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _setup_learning_tenant(code: str, prefix: str):
    db = SessionLocal()
    try:
        dist = Distributor(code=code, name=f"{code} Name", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()

        op = User(distributor_id=dist.id, username="operator", full_name="Op", role="operator", pin_hash=hash_pin("1111"))
        owner = User(distributor_id=dist.id, username="owner", full_name="Owner", role="owner", pin_hash=hash_pin("9999"))
        wh = Warehouse(distributor_id=dist.id, code="BAWANA", name="Bawana Hub", city="Delhi", address="Delhi")
        cust1 = Customer(
            distributor_id=dist.id,
            code=f"{prefix}-C1",
            name=f"{prefix} Traders",
            phone="9810011001",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("50000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        cust2 = Customer(
            distributor_id=dist.id,
            code=f"{prefix}-C2",
            name=f"{prefix} Electricals",
            phone="9810011002",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("5000.00"),
            outstanding_balance=Decimal("4500.00"),
            tier="B",
            payment_terms="15_days",
        )
        prod_a = Product(
            distributor_id=dist.id,
            sku=f"{prefix}-SKU-A",
            brand="Philips",
            category="Panel Light",
            model_name=f"{prefix} Philips 18W Cool White Panel",
            wattage=18,
            color_cct="Cool White",
            gst_rate=Decimal("18.00"),
            pack_size=20,
            base_price=Decimal("200.00"),
            reorder_level=10,
        )
        prod_b = Product(
            distributor_id=dist.id,
            sku=f"{prefix}-SKU-B",
            brand="Havells",
            category="Panel Light",
            model_name=f"{prefix} Havells 18W Warm White Panel",
            wattage=18,
            color_cct="Warm White",
            gst_rate=Decimal("18.00"),
            pack_size=20,
            base_price=Decimal("190.00"),
            reorder_level=10,
        )
        db.add_all([op, owner, wh, cust1, cust2, prod_a, prod_b])
        db.flush()

        db.add_all([
            Inventory(distributor_id=dist.id, product_id=prod_a.id, warehouse_id=wh.id, on_hand=200, reserved=0, damaged=0, blocked=0),
            Inventory(distributor_id=dist.id, product_id=prod_b.id, warehouse_id=wh.id, on_hand=200, reserved=0, damaged=0, blocked=0),
        ])
        db.commit()
        return {
            "dist_id": dist.id,
            "dist_code": dist.code,
            "op_id": op.id,
            "owner_id": owner.id,
            "wh_id": wh.id,
            "cust1_id": cust1.id,
            "cust1_name": cust1.name,
            "cust2_id": cust2.id,
            "prod_a_id": prod_a.id,
            "prod_a_sku": prod_a.sku,
            "prod_b_id": prod_b.id,
        }
    finally:
        db.close()


def test_mf11_unconfirmed_voice_never_writes_aliases_and_confirmed_order_learns():
    t = _setup_learning_tenant("MF11L1", "L1")
    op_hdr = _tenant_hdrs(t["dist_code"], "operator", "1111")

    # Unconfirmed voice process must NOT write to learned_aliases
    r_voice = client.post(
        "/api/v1/voice/process",
        headers=op_hdr,
        json={"text": f"{t['cust1_name']} ke liye 10 thanda gol light bhejo"},
    )
    assert r_voice.status_code == 200
    assert r_voice.json()["step"] in ("CLARIFICATION", "FAILED", "LISTENING", "RESOLVING", "PARSING")

    db = SessionLocal()
    try:
        assert db.query(LearnedAlias).filter(LearnedAlias.distributor_id == t["dist_id"]).count() == 0
    finally:
        db.close()

    # Verified order confirmation explicitly records learned alias
    r_order = client.post(
        "/api/v1/orders",
        headers=op_hdr,
        json={
            "customer_id": t["cust1_id"],
            "warehouse_id": t["wh_id"],
            "items": [{"product_id": t["prod_a_id"], "quantity": 10, "pack_units": "PCS"}],
            "learned_aliases": [
                {"entity_type": "PRODUCT", "entity_id": t["prod_a_id"], "phrase": "thanda gol light"}
            ],
        },
    )
    assert r_order.status_code == 200

    # New session / voice request resolves using the verified learned alias
    r_voice_2 = client.post(
        "/api/v1/voice/process",
        headers=op_hdr,
        json={"text": f"{t['cust1_name']} ke liye 5 thanda gol light"},
    )
    assert r_voice_2.status_code == 200
    data2 = r_voice_2.json()
    assert data2["draft"]["items"][0]["sku"] == t["prod_a_sku"]


def test_mf11_customer_context_conflict_detection_revocation_and_tenant_isolation():
    t1 = _setup_learning_tenant("MF11T1", "T1")
    t2 = _setup_learning_tenant("MF11T2", "T2")
    hdr1_owner = _tenant_hdrs(t1["dist_code"], "owner", "9999")
    hdr2_op = _tenant_hdrs(t2["dist_code"], "operator", "1111")

    # Global alias in T1
    r_global = client.post(
        "/api/v1/learning/aliases",
        headers=hdr1_owner,
        json={"entity_type": "PRODUCT", "entity_id": t1["prod_a_id"], "phrase": "special gol dabba"},
    )
    assert r_global.status_code == 200
    global_id = r_global.json()["id"]

    # Customer-specific override for cust2 -> prod_b
    r_ctx = client.post(
        "/api/v1/learning/aliases",
        headers=hdr1_owner,
        json={
            "entity_type": "PRODUCT",
            "entity_id": t1["prod_b_id"],
            "phrase": "special gol dabba",
            "context_customer_id": t1["cust2_id"],
        },
    )
    assert r_ctx.status_code == 200
    assert r_ctx.json()["status"] == "ACTIVE"

    db = SessionLocal()
    try:
        m1 = CatalogMatcher(db, distributor_id=t1["dist_id"])
        assert m1.match_product("special gol dabba", customer_id=t1["cust1_id"])[0].id == t1["prod_a_id"]
        assert m1.match_product("special gol dabba", customer_id=t1["cust2_id"])[0].id == t1["prod_b_id"]

        # Tenant T2 must never see T1's learned aliases
        m2 = CatalogMatcher(db, distributor_id=t2["dist_id"])
        assert m2.match_product("special gol dabba")[0] is None
    finally:
        db.close()

    # T2 API list is empty
    assert client.get("/api/v1/learning/aliases", headers=hdr2_op).json() == []

    # Competing global phrase for prod_b flags BOTH as CONFLICTING and blocks auto-resolution
    r_conflict = client.post(
        "/api/v1/learning/aliases",
        headers=hdr1_owner,
        json={"entity_type": "PRODUCT", "entity_id": t1["prod_b_id"], "phrase": "special gol dabba"},
    )
    assert r_conflict.status_code == 200
    assert r_conflict.json()["status"] == "CONFLICTING"

    db = SessionLocal()
    try:
        m1 = CatalogMatcher(db, distributor_id=t1["dist_id"])
        # Global phrase without cust2 context should no longer silently resolve as learned alias
        assert m1.match_product("special gol dabba", customer_id=t1["cust1_id"])[0] is None
    finally:
        db.close()

    # Revoke customer-specific alias -> cust2 also stops matching
    ctx_id = r_ctx.json()["id"]
    r_rev = client.post(f"/api/v1/learning/aliases/{ctx_id}/revoke", headers=hdr1_owner)
    assert r_rev.status_code == 200
    assert r_rev.json()["status"] == "REVOKED"

    db = SessionLocal()
    try:
        m1 = CatalogMatcher(db, distributor_id=t1["dist_id"])
        assert m1.match_product("special gol dabba", customer_id=t1["cust2_id"])[0] is None
        g_row = db.query(LearnedAlias).filter(LearnedAlias.id == global_id).first()
        assert g_row.status == "CONFLICTING"
    finally:
        db.close()


def test_mf11_whatsapp_signed_actions_pin_expiry_and_replay_guard():
    t = _setup_learning_tenant("MF11WA", "WA")
    op_hdr = _tenant_hdrs(t["dist_code"], "operator", "1111")
    owner_hdr = _tenant_hdrs(t["dist_code"], "owner", "9999")

    # Create order breaching cust2 credit limit (4500 + 2000*1.18 = 6860 > 5000)
    r_ord = client.post(
        "/api/v1/orders",
        headers=op_hdr,
        json={
            "customer_id": t["cust2_id"],
            "warehouse_id": t["wh_id"],
            "items": [{"product_id": t["prod_a_id"], "quantity": 10, "pack_units": "PCS"}],
        },
    )
    assert r_ord.status_code == 200
    assert r_ord.json()["status"] == "PENDING_APPROVAL"

    approvals = client.get("/api/v1/approvals?status=PENDING", headers=owner_hdr).json()
    assert len(approvals) == 1
    appr_id = approvals[0]["id"]

    # Outbound approval notification issues signed single-use tokens + simulated external boundary label
    r_send = client.post(f"/api/v1/intake/whatsapp/send-approval/{appr_id}", headers=op_hdr)
    assert r_send.status_code == 200
    send_data = r_send.json()
    assert send_data["external_provider_status"] == "BLOCKED_EXTERNAL"
    assert send_data["delivery_status"] == "SIMULATED_QUEUED"
    approve_token = send_data["approve_token"]

    # Wrong owner PIN rejected without consuming approval
    r_bad_pin = client.post(
        "/api/v1/intake/whatsapp/execute-action",
        headers=owner_hdr,
        json={"token": approve_token, "decision": "APPROVE", "owner_pin": "0000"},
    )
    assert r_bad_pin.status_code == 401

    # Valid owner PIN + signed token approves order once
    r_ok = client.post(
        "/api/v1/intake/whatsapp/execute-action",
        headers=owner_hdr,
        json={"token": approve_token, "decision": "APPROVE", "owner_pin": "9999"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "APPROVED"

    # Replaying same signed token is blocked with 401
    r_replay = client.post(
        "/api/v1/intake/whatsapp/execute-action",
        headers=owner_hdr,
        json={"token": approve_token, "decision": "APPROVE", "owner_pin": "9999"},
    )
    assert r_replay.status_code == 401

    # Expired token & clarification helper test
    db = SessionLocal()
    try:
        clar = build_clarification_whatsapp_notification(
            db,
            distributor_id=t["dist_id"],
            draft_id="DR-WA-1",
            prompt_text="Philips 18W mein kaunsa chahiye?",
            options=[{"label": "Cool White"}, {"label": "Warm White"}],
            user_id=t["op_id"],
        )
        assert clar["delivery_status"] == "SIMULATED_QUEUED"
        assert "1. Cool White" in clar["message_text"]

        exp_token = issue_whatsapp_action_token(
            db, distributor_id=t["dist_id"], action_type="APPROVAL_ACTION", target_id=str(appr_id), ttl_minutes=-1
        )
        db.commit()
        try:
            consume_whatsapp_action_token(db, exp_token, expected_action_type="APPROVAL_ACTION")
            assert False, "Expired token should have failed"
        except ActionTokenError as e:
            assert "expired" in str(e).lower()
    finally:
        db.close()
