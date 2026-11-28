from fastapi.testclient import TestClient

from app.main import app
from app.seed_data import seed_database
from app.services.nlp_parser import parse_quantity_and_unit, split_order_clauses
from tests.conftest import login_headers

client = TestClient(app)


def test_hindi_fractional_cartons_and_multi_clause_split():
    qty, unit, _ = parse_quantity_and_unit("dhai carton Philips 18W")
    assert qty == 2.5
    assert unit == "CARTON"

    qty2, unit2, _ = parse_quantity_and_unit("dedh carton Havells 36W")
    assert qty2 == 1.5
    assert unit2 == "CARTON"

    qty3, unit3, _ = parse_quantity_and_unit("2.5 carton")
    assert qty3 == 2.5
    assert unit3 == "CARTON"

    clauses = split_order_clauses(
        "Sharma Traders ke liye 50 Philips 18 watt cool white panels aur 1 carton Havells 36 watt batten ka order banao, Bawana godown se"
    )
    assert len(clauses) == 2


def test_multi_item_conversational_workflow_persistence_and_concurrency():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    # 1. Start with multi-item mixed units ("50 pieces Philips 18W cool white panel aur dhai carton ..." -> test exact stock at Bawana: 25 Havells 36W batten available, 100+ Philips)
    # Use 10 Philips 18W cool white panel aur 20 Havells 36W batten
    r1 = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "Sharma Traders ke liye 10 Philips 18 watt cool white panels aur 20 Havells 36 watt batten ka order banao, Bawana godown se",
        },
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["step"] == "VALIDATED"
    draft_id = d1["draft"]["draft_id"]
    assert draft_id is not None
    assert d1["draft"]["version"] == 1
    assert len(d1["draft"]["items"]) == 2
    assert d1["draft"]["items"][0]["quantity"] == 10
    assert d1["draft"]["items"][1]["quantity"] == 20
    assert d1["can_confirm"] is True

    # 2. Recover persistent draft via GET /voice/drafts/current (survives client reload / restart)
    r_cur = client.get("/api/v1/voice/drafts/current", headers=op_headers)
    assert r_cur.status_code == 200
    assert r_cur.json()["draft"]["draft_id"] == draft_id
    assert len(r_cur.json()["draft"]["items"]) == 2

    # 3. Conversational targeted correction: update ONLY line 2 ("Havells 20 nahi, 15 pieces karo"), leaving Philips 10 untouched!
    r2 = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "Havells 36 watt 20 nahi, 15 pieces karo",
            "draft_id": draft_id,
            "expected_version": d1["draft"]["version"],
        },
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert len(d2["draft"]["items"]) == 2
    assert d2["draft"]["items"][0]["quantity"] == 10  # Unchanged!
    assert d2["draft"]["items"][1]["quantity"] == 15  # Updated!
    assert d2["draft"]["version"] == 2

    # 4. Stale expected_version -> 409 Conflict!
    r_stale = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "line 1 30 nahi, 5 karo",
            "draft_id": draft_id,
            "expected_version": 1,
        },
    )
    assert r_stale.status_code == 409

    # 5. Add a 3rd item via "bhi add karo" with dhai carton math!
    # dhai carton = 2.5 cartons Philips 18W = 2.5 * 20 = 50 pcs (or add 10 Syska / Crompton)
    r3 = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "dhai carton Philips 18 watt cool white panel bhi add karo",
            "draft_id": draft_id,
            "expected_version": d2["draft"]["version"],
        },
    )
    assert r3.status_code == 200, r3.text
    d3 = r3.json()
    # Combined into item 0 (10 + 50 = 60 pcs) or kept alongside Havells 15 pcs -> total 2 items, Havells still 15 pcs!
    assert any(it["sku"] == "PHIL-18W-CW-PNL" and it["quantity"] == 60 for it in d3["draft"]["items"])
    assert any(it["sku"] == "HAVL-36W-CW-BAT" and it["quantity"] == 15 for it in d3["draft"]["items"])

    # 6. Inline PATCH item quantity & DELETE item line via persistent draft endpoints
    r_patch = client.patch(
        f"/api/v1/voice/drafts/{draft_id}/items/1",
        headers=op_headers,
        json={"quantity": 10, "pack_units": "PCS", "expected_version": d3["draft"]["version"]},
    )
    assert r_patch.status_code == 200
    d4 = r_patch.json()
    assert d4["draft"]["items"][1]["quantity"] == 10

    # Delete line 1 via voice ("Havells batten hatao") -> leaves only Philips 60 pcs and recalculates totals
    r_del = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "Havells batten hatao",
            "draft_id": draft_id,
            "expected_version": d4["draft"]["version"],
        },
    )
    assert r_del.status_code == 200, r_del.text
    d5 = r_del.json()
    assert len(d5["draft"]["items"]) == 1
    assert d5["draft"]["items"][0]["sku"] == "PHIL-18W-CW-PNL"
    assert d5["draft"]["items"][0]["quantity"] == 60
    assert float(d5["draft"]["subtotal"]) == 60 * 240.0

    # 7. Confirm persistent draft into real sales order & verify draft closes (CONVERTED)
    r_conf = client.post(
        f"/api/v1/voice/drafts/{draft_id}/confirm",
        headers=op_headers,
        json={"expected_version": d5["draft"]["version"]},
    )
    assert r_conf.status_code == 200, r_conf.text
    order = r_conf.json()
    assert order["status"] == "CONFIRMED"
    assert len(order["items"]) == 1
    assert order["items"][0]["quantity"] == 60

    # Current draft is now None (no longer active)
    r_after = client.get("/api/v1/voice/drafts/current", headers=op_headers)
    assert r_after.status_code == 200
    assert r_after.json() is None
