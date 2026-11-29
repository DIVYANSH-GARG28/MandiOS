from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.main import app
from app.models.models import Customer, Distributor, Inventory, Product, TallyQueue, User, Warehouse
from app.services.tally_service import enqueue_tally_sync, run_due_tally_retries

client = TestClient(app)


def _setup_mr06_tenant(code: str = "MR06-TALLY"):
    db = SessionLocal()
    try:
        dist = Distributor(code=code, name=f"{code} Wholesalers", city="Delhi", state="Delhi")
        db.add(dist)
        db.flush()
        op = User(distributor_id=dist.id, username="operator", full_name="Op", role="operator", pin_hash=hash_pin("1111"))
        acc = User(distributor_id=dist.id, username="accountant", full_name="Acc", role="accountant", pin_hash=hash_pin("5678"))
        wh = Warehouse(distributor_id=dist.id, code="MAIN", name="Main Godown", city="Delhi", address="Delhi")
        cust = Customer(
            distributor_id=dist.id,
            code="C-MR06",
            name="Kiran Lights",
            phone="9811112222",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("500000.00"),
            outstanding_balance=Decimal("0.00"),
            tier="A",
            payment_terms="15_days",
        )
        prod = Product(
            distributor_id=dist.id,
            sku="MR06-PNL-18W",
            brand="Philips",
            category="Panel Light",
            model_name="CorePanel 18W",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            base_price=Decimal("240.00"),
            gst_rate=Decimal("18.00"),
        )
        db.add_all([op, acc, wh, cust, prod])
        db.flush()
        db.add(Inventory(distributor_id=dist.id, warehouse_id=wh.id, product_id=prod.id, on_hand=500, reserved=0, damaged=0, blocked=0))
        db.commit()
        return {"code": code, "dist_id": dist.id, "wh_id": wh.id, "cust_id": cust.id, "prod_id": prod.id}
    finally:
        db.close()


def _hdrs(dist_code: str, username: str, pin: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"username": username, "pin": pin, "distributor_code": dist_code})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_mr06_tally_queue_unique_order_constraint_and_idempotent_enqueue():
    ctx = _setup_mr06_tenant("MR06-UNIQ")
    op_h = _hdrs(ctx["code"], "operator", "1111")

    r_ord = client.post(
        "/api/v1/orders",
        headers=op_h,
        json={
            "customer_id": ctx["cust_id"],
            "warehouse_id": ctx["wh_id"],
            "items": [{"product_id": ctx["prod_id"], "quantity": 5, "pack_units": "PCS"}],
        },
    )
    assert r_ord.status_code == 200, r_ord.text
    order_id = r_ord.json()["id"]

    db = SessionLocal()
    try:
        first_entry = db.query(TallyQueue).filter(TallyQueue.order_id == order_id).first()
        assert first_entry is not None

        # Application enqueue_tally_sync is idempotent for same order_id
        same_entry = enqueue_tally_sync(db, order_id, "<ENVELOPE/>", distributor_id=ctx["dist_id"])
        assert same_entry.id == first_entry.id

        # DB UNIQUE constraint rejects raw duplicate row for same order_id
        with pytest.raises(IntegrityError):
            db.add(
                TallyQueue(
                    distributor_id=ctx["dist_id"],
                    order_id=order_id,
                    status="PENDING",
                    attempts=0,
                    tally_xml="<ENVELOPE/>",
                    version=1,
                )
            )
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_mr06_background_retry_worker_backoff_and_reconciliation_safety():
    ctx = _setup_mr06_tenant("MR06-RETRY")
    op_h = _hdrs(ctx["code"], "operator", "1111")
    acc_h = _hdrs(ctx["code"], "accountant", "5678")

    order_ids = []
    for _ in range(3):
        res = client.post(
            "/api/v1/orders",
            headers=op_h,
            json={
                "customer_id": ctx["cust_id"],
                "warehouse_id": ctx["wh_id"],
                "items": [{"product_id": ctx["prod_id"], "quantity": 4, "pack_units": "PCS"}],
            },
        )
        assert res.status_code == 200
        order_ids.append(res.json()["id"])

    db = SessionLocal()
    try:
        rows = (
            db.query(TallyQueue)
            .filter(TallyQueue.distributor_id == ctx["dist_id"])
            .order_by(TallyQueue.id.asc())
            .all()
        )
        assert len(rows) == 3
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        # Row 0: FAILED but due for retry now
        rows[0].status = "FAILED"
        rows[0].attempts = 1
        rows[0].next_retry_at = now - timedelta(seconds=5)
        # Row 1: FAILED and NOT due yet (backoff 120s in future)
        rows[1].status = "FAILED"
        rows[1].attempts = 2
        rows[1].next_retry_at = now + timedelta(seconds=120)
        # Row 2: UNKNOWN_NEEDS_RECONCILIATION -> must NEVER be auto-retried
        rows[2].status = "UNKNOWN_NEEDS_RECONCILIATION"
        rows[2].attempts = 1
        db.commit()
        q0_id, q1_id, q2_id = rows[0].id, rows[1].id, rows[2].id
    finally:
        db.close()

    # In simulation mode with allow_simulation=False, background retry remains idle
    db = SessionLocal()
    try:
        idle = run_due_tally_retries(db, distributor_id=ctx["dist_id"], allow_simulation=False)
        assert idle["mode"] == "simulation_idle"
        assert idle["processed"] == 0
    finally:
        db.close()

    # Start live mock Tally HTTP endpoint returning CREATED
    class _OkTallyHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = b"<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS><VCHGUID>TALLY-BG-901</VCHGUID></RESPONSE>"
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _OkTallyHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    orig_sim = settings.TALLY_SIMULATION_MODE
    orig_ep = settings.TALLY_ENDPOINT
    try:
        settings.TALLY_SIMULATION_MODE = False
        settings.TALLY_ENDPOINT = f"http://127.0.0.1:{port}"

        res_retry = client.post("/api/v1/tally/retry-due", headers=acc_h)
        assert res_retry.status_code == 200, res_retry.text
        body = res_retry.json()
        assert body["mode"] == "live_http"
        assert body["processed"] == 1
        assert body["synced"] == 1

        db = SessionLocal()
        try:
            q0 = db.query(TallyQueue).filter(TallyQueue.id == q0_id).first()
            q1 = db.query(TallyQueue).filter(TallyQueue.id == q1_id).first()
            q2 = db.query(TallyQueue).filter(TallyQueue.id == q2_id).first()
            assert q0.status == "SYNCED"
            assert q0.tally_voucher_guid == "TALLY-BG-901"
            assert q1.status == "FAILED"  # Not yet due!
            assert q2.status == "UNKNOWN_NEEDS_RECONCILIATION"  # Untouched!
        finally:
            db.close()

        recon = client.get("/api/v1/tally/reconciliation", headers=acc_h).json()
        assert recon["retry_worker_enabled"] is True
        assert recon["unknown_needs_reconciliation"] == 1
    finally:
        settings.TALLY_SIMULATION_MODE = orig_sim
        settings.TALLY_ENDPOINT = orig_ep
        server.shutdown()
        server.server_close()


def test_mr06_alembic_tally_unique_migration_and_duplicate_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    clean_db = tmp_path / "mr06_clean.db"
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{clean_db}")
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{clean_db}")
    command.upgrade(cfg, "head")

    eng = create_engine(f"sqlite:///{clean_db}")
    with eng.connect() as conn:
        ddl = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='tally_queue'")).scalar()
        assert ddl is not None
        assert "uq_tally_queue_order_id" in ddl

    dup_db = tmp_path / "mr06_dups.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{dup_db}")
    cfg_dup = Config(str(alembic_ini))
    cfg_dup.set_main_option("sqlalchemy.url", f"sqlite:///{dup_db}")
    command.upgrade(cfg_dup, "1c8d9e0f1a2b")

    eng_dup = create_engine(f"sqlite:///{dup_db}")
    with eng_dup.begin() as conn:
        conn.execute(text("INSERT INTO distributors (id, name, code) VALUES (99, 'D99', 'D99')"))
        conn.execute(
            text("INSERT INTO warehouses (id, distributor_id, name, code, address) VALUES (99, 99, 'W99', 'W99', 'Delhi')")
        )
        conn.execute(
            text(
                "INSERT INTO customers (id, distributor_id, code, name, phone, city, state, credit_limit, outstanding_balance, tier, payment_terms, version) "
                "VALUES (99, 99, 'C99', 'Cust99', '9999999999', 'Delhi', 'Delhi', 100000, 0, 'A', '15_days', 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO users (id, distributor_id, username, full_name, role, pin_hash) "
                "VALUES (99, 99, 'u99', 'User 99', 'owner', 'hash99')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO orders (id, distributor_id, order_number, customer_id, warehouse_id, status, order_type, subtotal, gst_amount, total_amount, created_by_id, version) "
                "VALUES (99, 99, 'SO-99', 99, 99, 'CONFIRMED', 'SALES_ORDER', 100, 18, 118, 99, 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO tally_queue (distributor_id, order_id, status, attempts, tally_xml, version) "
                "VALUES (99, 99, 'PENDING', 0, '<ENVELOPE/>', 1), (99, 99, 'PENDING', 0, '<ENVELOPE/>', 1)"
            )
        )

    with pytest.raises(RuntimeError, match="uq_tally_queue_order_id"):
        command.upgrade(cfg_dup, "head")
