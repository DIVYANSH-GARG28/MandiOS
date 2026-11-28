from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.main import app
from app.models.models import Customer, Distributor, Inventory, Product, TallyQueue, User, Warehouse
from app.services.tally_service import (
    TallyLeaseConflictError,
    claim_tally_lease,
    generate_tally_sales_order_xml,
    parse_tally_xml_response,
    recover_stale_tally_leases,
    validate_tally_endpoint,
)
from tests.conftest import login_headers

client = TestClient(app)


def test_ssrf_guard_xxe_safety_and_interstate_igst_vs_cgst_sgst():
    with pytest.raises(ValueError, match="SSRF guard"):
        validate_tally_endpoint("http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError, match="SSRF guard"):
        validate_tally_endpoint("https://evil.example.org:9000")
    assert validate_tally_endpoint("http://127.0.0.1:9000").startswith("http://127.0.0.1")

    ok, err, _ = parse_tally_xml_response('<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><RESPONSE/>')
    assert ok is False and "DOCTYPE" in (err or "")

    db = SessionLocal()
    try:
        dist = Distributor(code="MF10-XML", name="Delhi Prime", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()
        wh_noida = Warehouse(distributor_id=dist.id, code="NOIDA", name="Noida Sector 63 Depot", city="Noida", address="Sec 63")
        cust_up = Customer(
            distributor_id=dist.id,
            code="C-UP",
            name="Noida Builders",
            phone="9810002222",
            city="Noida",
            state="Uttar Pradesh",
            credit_limit=Decimal("200000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        cust_dl = Customer(
            distributor_id=dist.id,
            code="C-DL",
            name="Delhi Traders",
            phone="9810003333",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("200000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku="MF10-SKU",
            brand="Philips",
            category="Panel Light",
            model_name="Panel 18W",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            base_price=Decimal("200.00"),
            gst_rate=Decimal("18.00"),
        )
        db.add_all([wh_noida, cust_up, cust_dl, prod])
        db.flush()

        from app.models.models import Order

        dummy_order = Order(
            distributor_id=dist.id,
            order_number="SO-2026-90001",
            customer_id=cust_up.id,
            warehouse_id=wh_noida.id,
            subtotal=Decimal("2000.00"),
            gst_amount=Decimal("360.00"),
            total_amount=Decimal("2360.00"),
            created_by_id=1,
            created_at=datetime.now(timezone.utc),
        )
        items = [{"product": prod, "quantity": 10, "unit_price": Decimal("200.00"), "total_price": Decimal("2000.00"), "pack_units": "PCS"}]

        igst_xml = generate_tally_sales_order_xml(dummy_order, cust_up, items, warehouse_name=wh_noida.name, company_name=dist.name)
        assert "<GODOWNNAME>Noida Sector 63 Depot</GODOWNNAME>" in igst_xml
        assert "<LEDGERNAME>Output IGST 18%</LEDGERNAME>" in igst_xml
        assert "Output CGST" not in igst_xml

        cgst_xml = generate_tally_sales_order_xml(dummy_order, cust_dl, items, warehouse_name="Bawana Hub", company_name=dist.name)
        assert "<GODOWNNAME>Bawana Hub</GODOWNNAME>" in cgst_xml
        assert "<LEDGERNAME>Output CGST 9%</LEDGERNAME>" in cgst_xml
        assert "<LEDGERNAME>Output SGST 9%</LEDGERNAME>" in cgst_xml
    finally:
        db.close()


def test_lease_locking_and_live_http_mock_tally_protocol():
    db = SessionLocal()
    try:
        dist = Distributor(code="MF10-HTTP", name="HTTP Tenant", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()
        op = User(distributor_id=dist.id, username="operator", full_name="Op", role="operator", pin_hash=hash_pin("1111"))
        acc = User(distributor_id=dist.id, username="accountant", full_name="Acc", role="accountant", pin_hash=hash_pin("5678"))
        wh = Warehouse(distributor_id=dist.id, code="BAWANA", name="Bawana Hub", city="Delhi", address="Delhi")
        cust = Customer(
            distributor_id=dist.id,
            code="C-DL2",
            name="Mohan Lights",
            phone="9810004444",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("300000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku="MF10-HTTP-SKU",
            brand="Havells",
            category="Batten",
            model_name="Havells 36W",
            wattage=36,
            color_cct="Cool White",
            pack_size=25,
            base_price=Decimal("300.00"),
            gst_rate=Decimal("18.00"),
        )
        db.add_all([op, acc, wh, cust, prod])
        db.flush()
        db.add(Inventory(distributor_id=dist.id, warehouse_id=wh.id, product_id=prod.id, on_hand=200, reserved=0, damaged=0, blocked=0))
        db.commit()
        ctx = {"code": dist.code, "dist_id": dist.id, "wh_id": wh.id, "cust_id": cust.id, "prod_id": prod.id}
    finally:
        db.close()

    op_h = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'username': 'operator', 'pin': '1111', 'distributor_code': ctx['code']}).json()['token']}"}
    acc_h = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'username': 'accountant', 'pin': '5678', 'distributor_code': ctx['code']}).json()['token']}"}

    # Create 3 orders -> 3 TallyQueue rows
    q_ids = []
    for _ in range(3):
        r_ord = client.post(
            "/api/v1/orders",
            headers=op_h,
            json={
                "customer_id": ctx["cust_id"],
                "warehouse_id": ctx["wh_id"],
                "items": [{"product_id": ctx["prod_id"], "quantity": 5, "pack_units": "PCS"}],
            },
        )
        assert r_ord.status_code == 200
    queue_rows = client.get("/api/v1/tally/queue", headers=acc_h).json()
    q_ids = [r["id"] for r in queue_rows]
    assert len(q_ids) == 3

    # Verify concurrent worker lease protection + stale lease restart recovery
    db = SessionLocal()
    try:
        leased = claim_tally_lease(db, q_ids[0], worker_id="worker-A", distributor_id=ctx["dist_id"], lease_seconds=30)
        assert leased.lease_owner == "worker-A"
        with pytest.raises(TallyLeaseConflictError):
            claim_tally_lease(db, q_ids[0], worker_id="worker-B", distributor_id=ctx["dist_id"], lease_seconds=30)

        # Simulate crashed worker with expired lease
        leased.lease_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=10)
        db.commit()
        recovered = recover_stale_tally_leases(db, distributor_id=ctx["dist_id"])
        assert recovered >= 1
    finally:
        db.close()

    # Live local HTTP XML Mock Server test (CREATED, LINEERROR, ReadTimeout->UNKNOWN)
    mode_box = {"mode": "CREATED"}

    class _MockTallyHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            m = mode_box["mode"]
            if m == "CREATED":
                body = b"<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS><VCHGUID>TALLY-VCH-777</VCHGUID></RESPONSE>"
                self.send_response(200)
                self.send_header("Content-Type", "application/xml")
                self.end_headers()
                self.wfile.write(body)
            elif m == "LINEERROR":
                body = b"<RESPONSE><CREATED>0</CREATED><ERRORS>1</ERRORS><LINEERROR>Stock Item Missing</LINEERROR></RESPONSE>"
                self.send_response(200)
                self.send_header("Content-Type", "application/xml")
                self.end_headers()
                self.wfile.write(body)
            elif m == "TIMEOUT":
                time.sleep(0.45)
                self.send_response(200)
                self.end_headers()

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockTallyHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    orig_sim = settings.TALLY_SIMULATION_MODE
    orig_ep = settings.TALLY_ENDPOINT
    orig_to = settings.TALLY_TIMEOUT_SECONDS
    try:
        settings.TALLY_SIMULATION_MODE = False
        settings.TALLY_ENDPOINT = f"http://127.0.0.1:{port}"
        settings.TALLY_TIMEOUT_SECONDS = 0.15

        # 1. CREATED response -> SYNCED + voucher GUID + XML download works
        mode_box["mode"] = "CREATED"
        r_ok = client.post("/api/v1/tally/sync", headers=acc_h, json={"queue_id": q_ids[0]})
        assert r_ok.status_code == 200 and r_ok.json()["status"] == "SYNCED"
        assert r_ok.json()["tally_voucher_guid"] == "TALLY-VCH-777"
        r_dl = client.get(f"/api/v1/tally/queue/{q_ids[0]}/xml", headers=acc_h)
        assert r_dl.status_code == 200 and "<ENVELOPE>" in r_dl.text

        # 2. LINEERROR -> FAILED with exponential backoff next_retry_at
        mode_box["mode"] = "LINEERROR"
        r_err = client.post("/api/v1/tally/sync", headers=acc_h, json={"queue_id": q_ids[1]})
        assert r_err.status_code == 200 and r_err.json()["status"] == "FAILED"
        assert "Stock Item Missing" in r_err.json()["error"]
        assert r_err.json()["next_retry_at"] is not None

        # 3. ReadTimeout -> UNKNOWN_NEEDS_RECONCILIATION, blocks blind retry, reconciles cleanly!
        mode_box["mode"] = "TIMEOUT"
        r_amb = client.post("/api/v1/tally/sync", headers=acc_h, json={"queue_id": q_ids[2]})
        assert r_amb.status_code == 200 and r_amb.json()["status"] == "UNKNOWN_NEEDS_RECONCILIATION"

        recon = client.get("/api/v1/tally/reconciliation", headers=acc_h).json()
        assert recon["unknown_needs_reconciliation"] == 1
        assert any(d["issue"] == "AMBIGUOUS_TALLY_POSTING" for d in recon["discrepancies"])

        # Blind retry MUST fail cleanly with 400 until reconciled
        assert client.post("/api/v1/tally/sync", headers=acc_h, json={"queue_id": q_ids[2]}).status_code == 400

        # Accountant reconciles manually after verifying Tally voucher exists
        r_rec = client.post(
            "/api/v1/tally/reconcile-unknown",
            headers=acc_h,
            json={"queue_id": q_ids[2], "action": "MARK_SYNCED_IN_TALLY", "voucher_guid": "TALLY-MAN-888"},
        )
        assert r_rec.status_code == 200 and r_rec.json()["status"] == "SYNCED"
    finally:
        settings.TALLY_SIMULATION_MODE = orig_sim
        settings.TALLY_ENDPOINT = orig_ep
        settings.TALLY_TIMEOUT_SECONDS = orig_to
        server.shutdown()
        server.server_close()
