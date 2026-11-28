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
