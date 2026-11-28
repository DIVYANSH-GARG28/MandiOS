import pytest
from decimal import Decimal
from app.core.database import SessionLocal
from app.models.models import Customer, Product, Warehouse, Order, Inventory, ApprovalRequest, TallyQueue
from app.schemas.schemas import VoiceProcessRequest, OrderDraft, OrderDraftItem
from app.services.voice_service import VoiceService
from app.services.order_service import OrderService
from app.services.tally_service import process_tally_queue_item
from app.seed_data import seed_database

@pytest.fixture(scope="module")
def db():
    seed_database()
    session = SessionLocal()
    yield session
    session.close()

def test_mandatory_voice_flow(db):
    voice_service = VoiceService(db)

    # Step 1 & 2: User says: "Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se."
    req = VoiceProcessRequest(
        text="Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se.",
        user_id=1
    )
    res = voice_service.process_voice_turn(req)

    # Assert extraction and validation
    assert res.intent == "CREATE_ORDER"
    assert res.draft.customer_id is not None
    assert "Sharma Traders" in res.draft.customer_name
    assert res.draft.warehouse_code == "BAWANA"
    assert len(res.draft.items) == 1
    assert res.draft.items[0].quantity == 50
    assert res.draft.items[0].wattage == 18
    assert res.draft.items[0].color_cct == "Cool White"
    assert res.validation_passed is True
    assert "50 pieces available hain" in res.speech_response
    assert "Credit verified hai" in res.speech_response

def test_clarification_ambiguous_cct(db):
    voice_service = VoiceService(db)

    # When CCT is omitted: "Sharma Traders ke liye 50 Philips 18 watt panels ka order banao"
    req = VoiceProcessRequest(
        text="Sharma Traders ke liye 50 Philips 18 watt panels ka order banao, Bawana godown se.",
        user_id=1
    )
    res = voice_service.process_voice_turn(req)

    # Must ask clarification between Cool White and Warm White!
    assert res.step == "CLARIFICATION"
    assert "Warm White chahiye ya Cool White" in res.speech_response
    assert len(res.clarifications) >= 2

def test_insufficient_stock_scenario(db):
    voice_service = VoiceService(db)

    # Request 40 units of HAVL-36W-CW-BAT in Bawana (where only 25 are available, but 60 in Bhagirath)
    req = VoiceProcessRequest(
        text="Sharma Traders ke liye 40 Havells 36 watt batten ka order banao, Bawana godown se.",
        user_id=1
    )
    res = voice_service.process_voice_turn(req)

    assert res.stock_validation is not None
    assert res.stock_validation.is_sufficient is False
    assert res.stock_validation.available_stock == 25
    assert "25 available hain" in res.speech_response
    assert "doosra godown" in res.speech_response or "Partial order" in res.speech_response

def test_credit_limit_breach_scenario(db):
    voice_service = VoiceService(db)

    # Sharma Electricals has ₹70,000 outstanding and ₹75,000 limit.
    # An order of 50 Philips 18W panels costs ₹12,000 + GST = ₹14,160.
    # Total projected balance reaches ₹84,160, breaching ₹75,000 limit!
    req = VoiceProcessRequest(
        text="Sharma Electricals ke liye 50 Philips 18 watt cool white panels ka order banao, Bawana godown se.",
        user_id=1
    )
    res = voice_service.process_voice_turn(req)

    assert res.requires_approval is True
    assert res.credit_validation.is_breached is True
    assert "Credit limit breach" in res.speech_response
    assert "owner approval" in res.speech_response

def test_order_creation_and_tally_queue(db):
    order_service = OrderService(db)
    cust = db.query(Customer).filter(Customer.code == "CUST-001").first()
    wh = db.query(Warehouse).filter(Warehouse.code == "BAWANA").first()
    prod = db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").first()

    inv_before = db.query(Inventory).filter(
        Inventory.product_id == prod.id,
        Inventory.warehouse_id == wh.id
    ).first()
    reserved_before = inv_before.reserved

    items = [{
        "product_id": prod.id,
        "quantity": 20,
        "pack_units": "PCS",
        "unit_price": prod.base_price,
        "notes": "Automated test order"
    }]

    order = order_service.create_sales_order(
        customer_id=cust.id,
        warehouse_id=wh.id,
        items=items,
        user_id=1,
        voice_transcript="Test voice order"
    )

    assert order.order_number.startswith("SO-2026-")
    assert order.status == "CONFIRMED"

    # Verify inventory was atomically reserved
    db.refresh(inv_before)
    assert inv_before.reserved == reserved_before + 20

    # Verify Tally sync was enqueued with valid XML
    tally_item = db.query(TallyQueue).filter(TallyQueue.order_id == order.id).first()
    assert tally_item is not None
    assert "<VOUCHERTYPENAME>Sales Order</VOUCHERTYPENAME>" in tally_item.tally_xml
    assert "<SIMULATION>TRUE</SIMULATION>" in tally_item.tally_xml

    # Test processing Tally sync
    synced_item = process_tally_queue_item(db, tally_item.id, simulate_failure=False)
    assert synced_item.status == "SYNCED"
    assert synced_item.sync_timestamp is not None


def test_clarification_voice_answer_and_correction(db):
    voice_service = VoiceService(db)

    # Step 1: Ambiguous CCT
    res1 = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Sharma Traders ke liye 50 Philips 18 watt panels ka order banao, Bawana godown se.",
        user_id=1
    ))
    assert res1.step == "CLARIFICATION"

    # Step 2: Answer "Cool White" via voice/text without restarting
    res2 = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Cool White",
        existing_draft=res1.draft,
        user_id=1
    ))
    assert res2.step == "VALIDATED"
    assert res2.draft.items[0].sku == "PHIL-18W-CW-PNL"
    assert res2.draft.items[0].quantity == 50

    # Step 3: Quantity correction "50 nahi, 15 pieces" updates draft totals & re-validates
    res3 = voice_service.process_voice_turn(VoiceProcessRequest(
        text="50 nahi, 15 pieces",
        existing_draft=res2.draft,
        user_id=1
    ))
    assert res3.step == "VALIDATED"
    assert res3.draft.items[0].quantity == 15
    assert res3.draft.subtotal == Decimal("3600.00")
    assert "15 pieces available hain" in res3.speech_response


def test_carton_conversion_and_missing_qty_and_unknown_sku(db):
    voice_service = VoiceService(db)

    # Carton math: Philips 18W panel pack_size=20 -> do carton = 40 pcs
    res_carton = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Sharma Traders ke liye do carton Philips 18 watt cool white panel ka order banao",
        user_id=1
    ))
    assert res_carton.step == "VALIDATED"
    assert res_carton.draft.items[0].quantity == 40
    assert res_carton.draft.items[0].cartons == 2.0

    # Missing quantity: must NOT treat "18 watt" as qty 18 or guess 50
    res_no_qty = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Sharma Traders ke liye Philips 18 watt cool white panel ka order banao",
        user_id=1
    ))
    assert res_no_qty.step == "CLARIFICATION"
    assert "Kitne pieces ya cartons" in res_no_qty.speech_response

    # Unknown SKU: must NOT guess random LED product
    res_unknown = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Sharma Traders ke liye 10 Sony Bravia TV ka order banao",
        user_id=1
    ))
    assert res_unknown.step == "FAILED"

    # Background noise / unclear
    res_noise = voice_service.process_voice_turn(VoiceProcessRequest(
        text=".",
        user_id=1
    ))
    assert res_noise.step == "FAILED"
    assert "Awaaz clear nahi aayi" in res_noise.speech_response


def test_ambiguous_customer_and_status_check(db):
    voice_service = VoiceService(db)

    # Ambiguous customer ("Sharma" matches Sharma Traders & Sharma Electricals)
    res_cust = voice_service.process_voice_turn(VoiceProcessRequest(
        text="Sharma ke liye 10 Philips 18 watt cool white panel",
        user_id=1
    ))
    assert res_cust.step == "CLARIFICATION"
    labels = [c.label for c in res_cust.clarifications]
    assert "Sharma Traders" in labels
    assert "Sharma Electricals" in labels

    # Order status check
    res_status = voice_service.process_voice_turn(VoiceProcessRequest(
        text="SO-2026-00001 ka status batao",
        user_id=1
    ))
    assert res_status.intent == "STATUS_CHECK"
    assert "SO-2026-00001" in res_status.speech_response


def test_stock_bypass_prevention_idempotency_and_cancellation(db):
    order_service = OrderService(db)
    cust = db.query(Customer).filter(Customer.code == "CUST-001").first()
    wh = db.query(Warehouse).filter(Warehouse.code == "BAWANA").first()
    batten = db.query(Product).filter(Product.sku == "HAVL-36W-CW-BAT").first()
    panel = db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").first()

    # Attempting to order 40 units where only 25 are available must fail
    with pytest.raises(ValueError, match="Insufficient available stock"):
        order_service.create_sales_order(
            customer_id=cust.id,
            warehouse_id=wh.id,
            items=[{"product_id": batten.id, "quantity": 40, "pack_units": "PCS"}],
            user_id=1,
        )

    # Idempotency check & atomic cancellation stock release
    inv = db.query(Inventory).filter(Inventory.product_id == panel.id, Inventory.warehouse_id == wh.id).first()
    reserved_start = inv.reserved
    idem = "TEST-IDEM-KEY-UNIQUE-1"
    o1 = order_service.create_sales_order(
        customer_id=cust.id,
        warehouse_id=wh.id,
        items=[{"product_id": panel.id, "quantity": 5, "pack_units": "PCS"}],
        user_id=1,
        idempotency_key=idem,
    )
    o2 = order_service.create_sales_order(
        customer_id=cust.id,
        warehouse_id=wh.id,
        items=[{"product_id": panel.id, "quantity": 5, "pack_units": "PCS"}],
        user_id=1,
        idempotency_key=idem,
    )
    assert o1.id == o2.id
    db.refresh(inv)
    assert inv.reserved == reserved_start + 5

    # Cancel order -> releases reserved stock
    cancelled = order_service.cancel_sales_order(o1.id, user_id=1, reason="Test cancel")
    assert cancelled.status == "CANCELLED"
    db.refresh(inv)
    assert inv.reserved == reserved_start


def test_approval_reject_and_auth_session_expiry(db):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.core.security import create_session_token
    from app.models.models import User
    from tests.conftest import login_headers

    client = TestClient(app)
    op_headers = login_headers(client, "operator", "1234")
    owner_headers = login_headers(client, "owner", "9999")

    # 1. Create an order that breaches Sharma Electricals credit limit (CUST-002)
    cust = db.query(Customer).filter(Customer.code == "CUST-002").first()
    wh = db.query(Warehouse).filter(Warehouse.code == "BAWANA").first()
    panel = db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").first()
    inv = db.query(Inventory).filter(Inventory.product_id == panel.id, Inventory.warehouse_id == wh.id).first()
    reserved_before = inv.reserved

    res_order = client.post("/api/v1/orders", headers=op_headers, json={
        "customer_id": cust.id,
        "warehouse_id": wh.id,
        "items": [{
            "product_id": panel.id,
            "quantity": 50,
            "pack_units": "PCS",
            "unit_price": "240.00",
            "total_price": "12000.00",
            "gst_amount": "2160.00"
        }]
    })
    assert res_order.status_code == 200
    order_data = res_order.json()
    assert order_data["status"] == "PENDING_APPROVAL"

    # Find pending approval
    approvals = client.get("/api/v1/approvals?status=PENDING", headers=owner_headers).json()
    target_appr = next(a for a in approvals if a["order_id"] == order_data["id"])

    # Wrong PIN rejected with 401
    bad_pin = client.post("/api/v1/approvals/action", headers=owner_headers, json={
        "approval_id": target_appr["id"],
        "action": "REJECT",
        "owner_pin": "0000"
    })
    assert bad_pin.status_code == 401

    # Valid Owner PIN rejects and releases reserved inventory
    good_reject = client.post("/api/v1/approvals/action", headers=owner_headers, json={
        "approval_id": target_appr["id"],
        "action": "REJECT",
        "owner_pin": "9999",
        "notes": "Over limit"
    })
    assert good_reject.status_code == 200
    assert good_reject.json()["order_status"] == "CANCELLED"
    db.refresh(inv)
    assert inv.reserved == reserved_before

    # 2. Auth login + expired session check
    login_res = client.post("/api/v1/auth/login", json={"username": "owner", "pin": "9999"})
    assert login_res.status_code == 200
    token = login_res.json()["token"]
    assert client.get("/api/v1/auth/verify", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    owner_user = db.query(User).filter(User.username == "owner").first()
    expired_token, _ = create_session_token(owner_user, expires_in_seconds=-10)
    expired_res = client.get("/api/v1/auth/verify", headers={"Authorization": f"Bearer {expired_token}"})
    assert expired_res.status_code == 401
