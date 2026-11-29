from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.main import app
from app.models.models import Customer, Distributor, Inventory, Product, User, Warehouse
from app.seed_data import seed_database
from app.services.nlp_parser import extract_intent, normalize_text, parse_quantity_and_unit, split_order_clauses
from tests.conftest import login_headers

client = TestClient(app)


def _setup_mr03_tenant():
    seed_database()
    db = SessionLocal()
    try:
        dist = db.query(Distributor).filter(Distributor.code == "MR03-DIST").first()
        if dist:
            return dist.id

        dist = Distributor(name="MR03 Wholesalers", code="MR03-DIST")
        db.add(dist)
        db.flush()

        wh_bawana = Warehouse(distributor_id=dist.id, name="Bawana Industrial Godown", code="BAWANA", address="Bawana, Delhi")
        wh_bhagirath = Warehouse(distributor_id=dist.id, name="Bhagirath Palace Hub", code="BHAGIRATH", address="Chandni Chowk, Delhi")
        wh_noida = Warehouse(distributor_id=dist.id, name="Noida Sector 63 Depot", code="NOIDA", address="Noida")
        db.add_all([wh_bawana, wh_bhagirath, wh_noida])
        db.flush()

        op = User(
            distributor_id=dist.id,
            username="mr03_op",
            full_name="MR03 Operator",
            role="operator",
            pin_hash=hash_pin("1111"),
        )
        db.add(op)

        cust = Customer(
            distributor_id=dist.id,
            code="CUST-RAMESH",
            name="Ramesh Electricals",
            phone="9876543210",
            city="Delhi",
            state="Delhi",
            credit_limit=Decimal("500000.00"),
            outstanding_balance=Decimal("10000.00"),
            tier="A",
        )
        db.add(cust)

        p_havells_18 = Product(
            distributor_id=dist.id,
            sku="HAVL-18W-CW-PNL",
            brand="Havells",
            category="Panel Light",
            model_name="Trim LED 18W",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            unit="PCS",
            base_price=Decimal("220.00"),
            gst_rate=Decimal("18.00"),
        )
        p_havells_36 = Product(
            distributor_id=dist.id,
            sku="HAVL-36W-CW-BAT",
            brand="Havells",
            category="Batten Light",
            model_name="Linea 36W Batten",
            wattage=36,
            color_cct="Cool White",
            pack_size=25,
            unit="PCS",
            base_price=Decimal("310.00"),
            gst_rate=Decimal("18.00"),
        )
        p_syska_cw = Product(
            distributor_id=dist.id,
            sku="SYSK-12W-CW-BAT",
            brand="Syska",
            category="Batten Light",
            model_name="Glow 12W CW",
            wattage=12,
            color_cct="Cool White",
            pack_size=20,
            unit="PCS",
            base_price=Decimal("160.00"),
            gst_rate=Decimal("18.00"),
        )
        p_syska_ww = Product(
            distributor_id=dist.id,
            sku="SYSK-12W-WW-BAT",
            brand="Syska",
            category="Batten Light",
            model_name="Glow 12W WW",
            wattage=12,
            color_cct="Warm White",
            pack_size=20,
            unit="PCS",
            base_price=Decimal("160.00"),
            gst_rate=Decimal("18.00"),
        )
        p_philips_18 = Product(
            distributor_id=dist.id,
            sku="PHIL-18W-CW-PNL",
            brand="Philips",
            category="Panel Light",
            model_name="FullGlow 18W Panel",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            unit="PCS",
            base_price=Decimal("240.00"),
            gst_rate=Decimal("18.00"),
        )
        p_wipro_15 = Product(
            distributor_id=dist.id,
            sku="WIPR-15W-CW-PNL",
            brand="Wipro",
            category="Panel Light",
            model_name="Garnet 15W Panel",
            wattage=15,
            color_cct="Cool White",
            pack_size=20,
            unit="PCS",
            base_price=Decimal("200.00"),
            gst_rate=Decimal("18.00"),
        )
        db.add_all([p_havells_18, p_havells_36, p_syska_cw, p_syska_ww, p_philips_18, p_wipro_15])
        db.flush()

        # Bawana: Havells plenty, Syska plenty, Wipro plenty, Philips only 10 pcs (insufficient for 2 cartons = 40!)
        # Bhagirath: ALL plenty (150+ each) so "dusre godown se bhej do" switches cleanly to Bhagirath!
        inv_rows = [
            (wh_bawana.id, p_havells_18.id, 100),
            (wh_bawana.id, p_havells_36.id, 100),
            (wh_bawana.id, p_syska_cw.id, 100),
            (wh_bawana.id, p_syska_ww.id, 100),
            (wh_bawana.id, p_philips_18.id, 10),
            (wh_bawana.id, p_wipro_15.id, 120),
            (wh_bhagirath.id, p_havells_18.id, 200),
            (wh_bhagirath.id, p_havells_36.id, 200),
            (wh_bhagirath.id, p_syska_cw.id, 200),
            (wh_bhagirath.id, p_syska_ww.id, 200),
            (wh_bhagirath.id, p_philips_18.id, 200),
            (wh_bhagirath.id, p_wipro_15.id, 200),
            (wh_noida.id, p_havells_18.id, 50),
            (wh_noida.id, p_philips_18.id, 5),
            (wh_noida.id, p_wipro_15.id, 100),
        ]
        for wid, pid, qty in inv_rows:
            db.add(Inventory(distributor_id=dist.id, warehouse_id=wid, product_id=pid, on_hand=qty, reserved=0, damaged=0, blocked=0))

        db.commit()
        return dist.id
    finally:
        db.close()


@pytest.mark.parametrize(
    "text,expected_intent",
    [
        ("Syska wala item hata do", "REMOVE_ITEM"),
        ("Syska wala item hatado", "REMOVE_ITEM"),
        ("pehle line ko nikal do", "REMOVE_ITEM"),
        ("Order cancel kar do", "CANCEL"),
        ("rehne do", "CANCEL"),
        ("Total batao", "ORDER_SUMMARY"),
        ("Total kitna hua", "ORDER_SUMMARY"),
        ("Bill batao", "ORDER_SUMMARY"),
        ("Dusre godown se bhej do", "SWITCH_WAREHOUSE"),
        ("Doosre godown se bhejdo", "SWITCH_WAREHOUSE"),
        ("Noida se bhej do", "SWITCH_WAREHOUSE"),
        ("Do carton wala item badal do", "REPLACE_ITEM"),
        ("Havells ke 5 aur add karo", "ADD_ITEM"),
        ("Havells ke 5 piece aur add kar do", "ADD_ITEM"),
        ("50 nahi, 15 pieces kar do", "CORRECTION"),
        ("Haan, confirm karo", "CONFIRM_INTENT"),
        ("Sharma Electricals ka udhaar kitna hai", "BALANCE_ENQUIRY"),
        ("Philips 18W ka stock kitna hai Bawana mein", "STOCK_ENQUIRY"),
    ],
)
def test_mr03_hinglish_intent_classification(text, expected_intent):
    assert extract_intent(text) == expected_intent


@pytest.mark.parametrize(
    "text,expected_qty,expected_unit",
    [
        ("Syska wala item hata do", None, "PCS"),
        ("Dusre godown se bhej do", None, "PCS"),
        ("Do carton Philips 18W cool white panel", 2, "CARTON"),
        ("Do carton wala item badal do", 2, "CARTON"),
        ("50 nahi, 15 pieces kar do", 15, "PCS"),
        ("Havells ke 5 aur add karo", 5, "PCS"),
        ("dhai carton Havells 36W", 2.5, "CARTON"),
        ("dedh sau piece", 150, "PCS"),
        ("do hazaar pieces", 2000, "PCS"),
        ("paune do carton", 1.75, "CARTON"),
        ("सवा सौ पीस", 125, "PCS"),
    ],
)
def test_mr03_do_imperative_vs_numeric_disambiguation(text, expected_qty, expected_unit):
    qty, unit, _ = parse_quantity_and_unit(text)
    assert qty == expected_qty
    assert unit == expected_unit


def test_mr03_split_clauses_preserves_additive_phrase():
    clauses = split_order_clauses("Havells ke 5 aur add karo")
    assert len(clauses) == 1
    assert "Havells" in clauses[0]
    assert "havells" in normalize_text(clauses[0])


def test_mr03_six_turn_multi_item_conversational_repair_sequence():
    _setup_mr03_tenant()
    op_hdrs = login_headers(client, "mr03_op", "1111")

    # Turn 1: Multi-item creation (Havells resolved 10 + Syska resolved/clarification 5)
    t1 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Ramesh Electricals ke liye 10 Havells 18W Cool White panel aur 5 Syska 12W Cool White batten add karo"},
    )
    assert t1.status_code == 200, t1.text
    r1 = t1.json()
    assert r1["step"] == "VALIDATED"
    assert len(r1["draft"]["items"]) == 2
    draft_id = r1["draft"]["draft_id"]
    ver = r1["draft"]["version"]

    # Turn 2: "Syska wala item hata do" -> must NOT cancel order or interpret 'do' as 2!
    t2 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Syska wala item hata do", "draft_id": draft_id, "expected_version": ver},
    )
    assert t2.status_code == 200, t2.text
    r2 = t2.json()
    assert r2["intent"] == "REMOVE_ITEM"
    assert len(r2["draft"]["items"]) == 1
    assert r2["draft"]["items"][0]["sku"] == "HAVL-18W-CW-PNL"
    assert r2["draft"]["items"][0]["quantity"] == 10
    ver = r2["draft"]["version"]

    # Turn 3: "Havells ke 5 aur add karo" -> adds +5 cleanly to single resolved Havells item (10 -> 15)
    t3 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Havells ke 5 aur add karo", "draft_id": draft_id, "expected_version": ver},
    )
    assert t3.status_code == 200, t3.text
    r3 = t3.json()
    assert r3["intent"] == "ADD_ITEM"
    assert len(r3["draft"]["items"]) == 1
    assert r3["draft"]["items"][0]["sku"] == "HAVL-18W-CW-PNL"
    assert r3["draft"]["items"][0]["quantity"] == 15
    ver = r3["draft"]["version"]

    # Turn 4: Add "Do carton Philips 18W Cool White panel bhi add karo" -> 40 pcs -> Bawana only has 10 -> STOCK_ISSUE!
    t4 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Do carton Philips 18W Cool White panel bhi add karo", "draft_id": draft_id, "expected_version": ver},
    )
    assert t4.status_code == 200, t4.text
    r4 = t4.json()
    assert r4["step"] == "STOCK_ISSUE"
    assert len(r4["draft"]["items"]) == 2
    assert r4["draft"]["items"][1]["sku"] == "PHIL-18W-CW-PNL"
    assert r4["draft"]["items"][1]["quantity"] == 40
    ver = r4["draft"]["version"]

    # Turn 5: "Dusre godown se bhej do" -> switches cleanly to Bhagirath Palace Hub -> VALIDATED!
    t5 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Dusre godown se bhej do", "draft_id": draft_id, "expected_version": ver},
    )
    assert t5.status_code == 200, t5.text
    r5 = t5.json()
    assert r5["intent"] == "SWITCH_WAREHOUSE"
    assert r5["draft"]["warehouse_code"] == "BHAGIRATH"
    assert r5["step"] == "VALIDATED"
    assert r5["draft"]["items"][0]["quantity"] == 15
    assert r5["draft"]["items"][1]["quantity"] == 40
    ver = r5["draft"]["version"]

    # Turn 6: "Do carton wala item badal do" -> asks replacement product, then "Wipro 15W Cool White panel" replaces item #2!
    t6a = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Do carton wala item badal do", "draft_id": draft_id, "expected_version": ver},
    )
    assert t6a.status_code == 200, t6a.text
    r6a = t6a.json()
    assert r6a["intent"] == "REPLACE_ITEM"
    assert r6a["step"] == "CLARIFICATION"
    assert r6a["draft"]["items"][0]["sku"] == "HAVL-18W-CW-PNL"
    assert r6a["draft"]["items"][1]["resolved"] is False
    ver = r6a["draft"]["version"]

    t6b = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Wipro 15W Cool White panel", "draft_id": draft_id, "expected_version": ver},
    )
    assert t6b.status_code == 200, t6b.text
    r6b = t6b.json()
    assert r6b["step"] == "VALIDATED"
    assert len(r6b["draft"]["items"]) == 2
    assert r6b["draft"]["items"][0]["sku"] == "HAVL-18W-CW-PNL"
    assert r6b["draft"]["items"][0]["quantity"] == 15
    assert r6b["draft"]["items"][1]["sku"] == "WIPR-15W-CW-PNL"
    assert r6b["draft"]["items"][1]["quantity"] == 40
    ver = r6b["draft"]["version"]

    # Turn 7: "Total batao" -> reads accurate totals without altering items
    t7 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Total batao", "draft_id": draft_id, "expected_version": ver},
    )
    assert t7.status_code == 200, t7.text
    r7 = t7.json()
    assert r7["intent"] == "ORDER_SUMMARY"
    assert len(r7["draft"]["items"]) == 2
    assert Decimal(str(r7["draft"]["subtotal"])) == Decimal("11300.00")  # 15*220 + 40*200 = 3300 + 8000 = 11300
    assert Decimal(str(r7["draft"]["total_amount"])) == Decimal("13334.00")


def test_mr03_pending_clarification_not_corrupted_by_meta_or_removal():
    _setup_mr03_tenant()
    op_hdrs = login_headers(client, "mr03_op", "1111")

    # Start draft with resolved Havells + ambiguous Syska 12W (missing Cool/Warm White)
    t1 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Ramesh Electricals ke liye 10 Havells 18W Cool White panel aur 5 Syska 12W batten"},
    )
    assert t1.status_code == 200, t1.text
    r1 = t1.json()
    assert r1["step"] == "CLARIFICATION"
    assert len(r1["draft"]["items"]) == 2
    assert r1["draft"]["items"][0]["resolved"] is True
    assert r1["draft"]["items"][1]["resolved"] is False
    draft_id = r1["draft"]["draft_id"]
    ver = r1["draft"]["version"]

    # Meta command "Total batao" MUST NOT overwrite pending Syska item!
    t2 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Total batao", "draft_id": draft_id, "expected_version": ver},
    )
    assert t2.status_code == 200
    r2 = t2.json()
    assert r2["intent"] == "ORDER_SUMMARY"
    assert len(r2["draft"]["items"]) == 2
    assert r2["draft"]["items"][1]["resolved"] is False
    ver = r2["draft"]["version"]

    # "Syska wala item hata do" MUST remove pending Syska and validate Havells cleanly!
    t3 = client.post(
        "/api/v1/voice/process",
        headers=op_hdrs,
        json={"text": "Syska wala item hata do", "draft_id": draft_id, "expected_version": ver},
    )
    assert t3.status_code == 200
    r3 = t3.json()
    assert r3["step"] == "VALIDATED"
    assert len(r3["draft"]["items"]) == 1
    assert r3["draft"]["items"][0]["sku"] == "HAVL-18W-CW-PNL"
