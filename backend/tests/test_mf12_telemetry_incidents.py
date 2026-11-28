from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.models.models import AuditLog, Customer, Distributor, Inventory, Order, Product, TallyQueue, User, Warehouse

client = TestClient(app)


def _setup_telemetry_tenant(code: str, prefix: str):
    db = SessionLocal()
    try:
        dist = Distributor(code=code, name=f"{code} Name", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()

        op = User(distributor_id=dist.id, username="operator", full_name="Op", role="operator", pin_hash=hash_pin("1111"))
        owner = User(distributor_id=dist.id, username="owner", full_name="Owner", role="owner", pin_hash=hash_pin("9999"))
        acc = User(distributor_id=dist.id, username="accountant", full_name="Acc", role="accountant", pin_hash=hash_pin("5678"))
        wh = Warehouse(distributor_id=dist.id, code="BAWANA", name="Bawana Hub", city="Delhi", address="Delhi")
        cust = Customer(
            distributor_id=dist.id,
            code=f"{prefix}-C1",
            name=f"{prefix} Sharma Traders",
            phone="9810099001",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("200000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku=f"{prefix}-18W-CW",
            brand="Philips",
            category="Panel Light",
            model_name=f"{prefix} 18W Cool White Panel",
            wattage=18,
            color_cct="Cool White",
            gst_rate=Decimal("18.00"),
            pack_size=20,
            base_price=Decimal("200.00"),
            reorder_level=10,
        )
        db.add_all([op, owner, acc, wh, cust, prod])
        db.flush()
        db.add(Inventory(distributor_id=dist.id, product_id=prod.id, warehouse_id=wh.id, on_hand=500, reserved=0, damaged=0, blocked=0))
        db.commit()
        return {
            "dist_id": dist.id,
            "dist_code": dist.code,
            "wh_id": wh.id,
            "cust_id": cust.id,
            "cust_name": cust.name,
            "prod_id": prod.id,
            "sku": prod.sku,
        }
    finally:
        db.close()


def _hdrs(code: str, username: str, pin: str):
    r = client.post("/api/v1/auth/login", json={"username": username, "pin": pin, "distributor_code": code})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_mf12_zero_safe_kpis_eligible_denominator_demo_and_tally_separation():
    t = _setup_telemetry_tenant("MF12KPI", "K12")
    op_h = _hdrs(t["dist_code"], "operator", "1111")
    owner_h = _hdrs(t["dist_code"], "owner", "9999")
    acc_h = _hdrs(t["dist_code"], "accountant", "5678")

    # 1. Zero-denominator safe KPIs before any events
    r_zero = client.get("/api/v1/telemetry/kpis", headers=owner_h)
    assert r_zero.status_code == 200
    z = r_zero.json()
    assert z["eligible_denominator_zero"] is True
    assert z["routine_automation_rate_pct"] == 0.0
    assert z["target_routine_automation_pct"] == 70.0
    assert "target benchmark" in z["target_benchmark_label"].lower()

    # 2. Unconfirmed / failed routine-eligible sessions stay in denominator
    r_unmatched = client.post(
        "/api/v1/voice/process",
        headers=op_h,
        json={"text": f"{t['cust_name']} ke liye 10 unknown xyz widget bhejo"},
    )
    assert r_unmatched.status_code == 200
    assert r_unmatched.json()["step"] in ("PARSING", "FAILED")

    r_failed_evt = client.post(
        "/api/v1/telemetry/events",
        headers=op_h,
        json={"intake_channel": "WHATSAPP_TEXT", "outcome": "FAILED", "routine_eligible_at_intake": True, "is_demo": False},
    )
    assert r_failed_evt.status_code == 200

    # 3. Successful routine automated voice-to-draft-to-confirm order (1 automated / 3 eligible = 33.3%)
    r_ok_voice = client.post(
        "/api/v1/voice/process",
        headers=op_h,
        json={"text": f"{t['cust_name']} ke liye 5 {t['sku']} Bawana godown se"},
    )
    assert r_ok_voice.status_code == 200
    d = r_ok_voice.json()["draft"]
    r_confirm = client.post(
        f"/api/v1/voice/drafts/{d['draft_id']}/confirm",
        headers=op_h,
        json={"expected_version": d["version"]},
    )
    assert r_confirm.status_code == 200
    order_id = r_confirm.json()["id"]

    # 4. Demo session must NOT inflate default live KPIs
    r_demo = client.post(
        "/api/v1/telemetry/events",
        headers=op_h,
        json={"intake_channel": "VOICE_LIVE", "outcome": "COMPLETED_AUTOMATED", "routine_eligible_at_intake": True, "is_demo": True},
    )
    assert r_demo.status_code == 200

    # Simulate Tally sync on confirmed order -> excluded from live_tally_sync_rate_pct
    q_items = client.get("/api/v1/tally/queue", headers=acc_h).json()
    assert len(q_items) == 1
    r_sim = client.post("/api/v1/tally/sync", headers=acc_h, json={"queue_id": q_items[0]["id"], "simulate_failure": False})
    assert r_sim.status_code == 200

    live_kpi = client.get("/api/v1/telemetry/kpis?include_demo=false", headers=owner_h).json()
    assert live_kpi["routine_eligible_total"] == 3
    assert live_kpi["routine_automated_count"] == 1
    assert live_kpi["failed_eligible_count"] == 1
    assert live_kpi["routine_automation_rate_pct"] == 33.3
    assert live_kpi["simulated_tally_count"] == 1
    assert live_kpi["live_tally_evaluated"] == 0
    assert live_kpi["live_tally_sync_rate_pct"] == 0.0

    with_demo_kpi = client.get("/api/v1/telemetry/kpis?include_demo=true", headers=owner_h).json()
    assert with_demo_kpi["routine_eligible_total"] == 4
    assert with_demo_kpi["routine_automated_count"] == 2

    # 5. Export RBAC & privacy check: operator blocked 403, owner gets anonymized CSV without customer names/phones
    assert client.get("/api/v1/telemetry/export?format=csv", headers=op_h).status_code == 403
    r_csv = client.get("/api/v1/telemetry/export?format=csv", headers=owner_h)
    assert r_csv.status_code == 200
    assert t["cust_name"] not in r_csv.text
    assert "9810099001" not in r_csv.text
    assert "intake_channel,outcome,routine_eligible_at_intake" in r_csv.text

    # 6. Incident workflow + AuditLog
    r_inc = client.post(
        "/api/v1/telemetry/incidents",
        headers=op_h,
        json={
            "order_id": order_id,
            "category": "STOCK_MISMATCH",
            "severity": "HIGH",
            "title": "Physical rack count 2 pcs lower",
            "description": "Counted 498 instead of 500 on shelf B2.",
        },
    )
    assert r_inc.status_code == 200
    inc_id = r_inc.json()["id"]
    assert r_inc.json()["status"] == "OPEN"

    # Operator cannot transition incident status
    assert client.patch(f"/api/v1/telemetry/incidents/{inc_id}", headers=op_h, json={"status": "RESOLVED"}).status_code == 403

    # Accountant investigates & Owner resolves
    r_inv = client.patch(
        f"/api/v1/telemetry/incidents/{inc_id}",
        headers=acc_h,
        json={"status": "INVESTIGATING", "resolution_notes": "Checking bin card."},
    )
    assert r_inv.status_code == 200
    assert r_inv.json()["status"] == "INVESTIGATING"

    r_res = client.patch(
        f"/api/v1/telemetry/incidents/{inc_id}",
        headers=owner_h,
        json={"status": "RESOLVED", "resolution_notes": "Cycle count adjusted."},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "RESOLVED"
    assert r_res.json()["resolved_at"] is not None

    kpi_after = client.get("/api/v1/telemetry/kpis", headers=owner_h).json()
    assert kpi_after["open_incidents_count"] == 0
    assert kpi_after["resolved_incidents_count"] == 1

    db = SessionLocal()
    try:
        audits = db.query(AuditLog).filter(AuditLog.distributor_id == t["dist_id"], AuditLog.entity_type == "INCIDENT").all()
        actions = {a.action for a in audits}
        assert {"INCIDENT_REPORTED", "INCIDENT_INVESTIGATING", "INCIDENT_RESOLVED"}.issubset(actions)
    finally:
        db.close()
