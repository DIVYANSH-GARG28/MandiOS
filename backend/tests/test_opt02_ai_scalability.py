from decimal import Decimal
import io
import threading
import time
from fastapi.testclient import TestClient

from app.core import database
from app.core.security import hash_pin
from app.main import app
from app.models.models import (
    Customer,
    Distributor,
    Inventory,
    Product,
    ProductEmbedding,
    User,
    Warehouse,
)
from app.services import semantic_matcher
from app.services.speech_service import evaluate_speech_numeric_safety


def _setup_tenant(code: str, username: str = "opt02-op"):
    with database.SessionLocal.begin() as db:
        dist = Distributor(code=code, name=f"{code} Distributor")
        db.add(dist)
        db.flush()
        user = User(
            distributor_id=dist.id,
            username=username,
            full_name="OPT-02 Operator",
            role="owner",
            pin_hash=hash_pin("1234"),
        )
        wh = Warehouse(
            distributor_id=dist.id,
            code="BAWANA",
            name="Bawana Godown",
            city="Delhi",
            address="Sector 5 Bawana",
        )
        cust1 = Customer(
            distributor_id=dist.id,
            code=f"{code}-C1",
            name="Sharma Traders",
            phone="9999990001",
            credit_limit=Decimal("500000"),
            outstanding_balance=Decimal("0"),
            tier="A",
        )
        cust2 = Customer(
            distributor_id=dist.id,
            code=f"{code}-C2",
            name="Sharma Electricals",
            phone="9999990002",
            credit_limit=Decimal("500000"),
            outstanding_balance=Decimal("0"),
            tier="A",
        )
        p1 = Product(
            distributor_id=dist.id,
            sku="PHIL-18W-CW-PNL",
            brand="Philips",
            category="Panel Light",
            model_name="UltraSlim Square LED Panel 18W",
            wattage=18,
            color_cct="Cool White",
            pack_size=20,
            base_price=Decimal("240.00"),
            gst_rate=Decimal("18.00"),
        )
        p2 = Product(
            distributor_id=dist.id,
            sku="HAVL-36W-CW-BAT",
            brand="Havells",
            category="Batten Light",
            model_name="Platina 4ft LED Batten 36W",
            wattage=36,
            color_cct="Cool White",
            pack_size=25,
            base_price=Decimal("290.00"),
            gst_rate=Decimal("18.00"),
        )
        db.add_all([user, wh, cust1, cust2, p1, p2])
        db.flush()
        db.add_all([
            Inventory(distributor_id=dist.id, warehouse_id=wh.id, product_id=p1.id, on_hand=1000),
            Inventory(distributor_id=dist.id, warehouse_id=wh.id, product_id=p2.id, on_hand=1000),
        ])
        return dist.id, user.id, cust1.id, wh.id, p1.id, p2.id


def test_persistent_versioned_and_incremental_embeddings(monkeypatch):
    dist_id, _, _, _, p1_id, _ = _setup_tenant("OPT02-EMB")

    encode_calls = []
    real_embed = semantic_matcher._embed_texts_with_version

    def counting_embed(texts, batch_size=32):
        encode_calls.append(len(texts))
        return real_embed(texts, batch_size=batch_size)

    monkeypatch.setattr("app.services.semantic_matcher._embed_texts_with_version", counting_embed)

    with database.SessionLocal() as db:
        first = semantic_matcher.sync_catalog_embeddings(db, dist_id, batch_size=32)
        assert first["indexed"] == 2
        assert first["unchanged"] == 0
        assert sum(encode_calls) == 2

        encode_calls.clear()
        second = semantic_matcher.sync_catalog_embeddings(db, dist_id, batch_size=32)
        assert second["indexed"] == 0
        assert second["unchanged"] == 2
        assert encode_calls == []

        # Updating only 1 SKU should re-encode ONLY that 1 delta SKU
        p1 = db.query(Product).filter(Product.id == p1_id).first()
        p1.aliases = "chhat slim panel 18 watt"
        db.commit()

        delta = semantic_matcher.sync_catalog_embeddings(db, dist_id, batch_size=32)
        assert delta["indexed"] == 1
        assert delta["unchanged"] == 1
        assert encode_calls == [1]

        # Ranking should reuse cached/persistent vectors and only encode the 1-item query
        encode_calls.clear()
        ranked = semantic_matcher.rank_products_from_persistent_index(
            db, dist_id, "chhat slim panel 18 watt", top_k=2
        )
        assert ranked and ranked[0][1].id == p1_id
        assert encode_calls == [1]


def test_csv_product_import_indexes_incrementally_and_matches_unseen_brand():
    dist_id, _, _, _, _, _ = _setup_tenant("OPT02-CSV", username="opt02-csv")
    csv_body = (
        "sku,brand,category,model_name,wattage,color_cct,pack_size,base_price,gst_rate,reorder_level,aliases\n"
        "BAJAJ-20W-CW-PNL,Bajaj,Panel Light,Bajaj Slim Panel 20W,20,Cool White,20,210.00,18.00,20,bajaj 20 watt panel\n"
    )
    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "opt02-csv", "pin": "1234"}).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        res_imp = client.post(
            "/api/v1/onboarding/import/products",
            headers=headers,
            files={"file": ("products.csv", io.BytesIO(csv_body.encode("utf-8")), "text/csv")},
        )
        assert res_imp.status_code == 200, res_imp.text
        assert res_imp.json()["imported_count"] == 1

        with database.SessionLocal() as db:
            bajaj = db.query(Product).filter(Product.distributor_id == dist_id, Product.sku == "BAJAJ-20W-CW-PNL").first()
            assert bajaj is not None
            emb = db.query(ProductEmbedding).filter(ProductEmbedding.product_id == bajaj.id).first()
            assert emb is not None and len(emb.vector_blob) > 0

        res_voice = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={"text": "Sharma Traders ko 10 Bajaj 20W cool white panel bhejo"},
        )
        assert res_voice.status_code == 200
        body = res_voice.json()
        assert body["step"] in ("REVIEW", "VALIDATING", "VALIDATED", "STOCK_ISSUE")
        assert body["draft"]["items"][0]["sku"] == "BAJAJ-20W-CW-PNL"


def test_speech_numeric_safety_flags_wattage_confusion_missing_qty_and_trailing_two():
    # Multi-wattage hallucination (19W Wipro 15W / 64W, 36W)
    _, flag_mw, reasons_mw = evaluate_speech_numeric_safety(
        "Gupta Light House ko 19W Wipro 15W cool white panel",
        confidence=91.0,
        avg_logprob=-0.25,
        language="hi",
    )
    assert flag_mw is True
    assert any("wattage" in r.lower() for r in reasons_mw)

    # Missing/erased qty + spoke wattage phrasing "Athara Vaatkul" must not leak qty 18 quietly
    _, flag_missing, _ = evaluate_speech_numeric_safety(
        "Sharma Traders Khylips Athara Vaatkul White Panel",
        confidence=85.0,
        avg_logprob=-0.30,
        language="hi",
    )
    assert flag_missing is True

    # Trailing "do" -> "2" ambiguity
    _, flag_two, reasons_two = evaluate_speech_numeric_safety(
        "Sharma Traders Philips 18W cool white panel 2",
        confidence=92.0,
        avg_logprob=-0.22,
        language="hi",
    )
    assert flag_two is True
    assert any("trailing '2'" in r.lower() for r in reasons_two)

    # Unexpected non-HI/EN script (Urdu) even if Whisper tags hi
    _, flag_urdu, _ = evaluate_speech_numeric_safety(
        "بجاج لائٹن 67 فلپس 18W پینل",
        confidence=96.0,
        avg_logprob=-0.20,
        language="hi",
    )
    assert flag_urdu is True

    # Confident unambiguous speech stays unflagged
    nums, flag_clean, reasons_clean = evaluate_speech_numeric_safety(
        "Order 80 Havells 36W Cool White Batten for Gupta Light House",
        confidence=94.0,
        avg_logprob=-0.18,
        language="en",
    )
    assert nums == ["80"]
    assert flag_clean is False
    assert reasons_clean == []


def test_uncertain_audio_draft_blocks_confirm_and_orders_until_explicitly_verified():
    _setup_tenant("OPT02-VERIFY", username="opt02-ver")
    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "opt02-ver", "pin": "1234"}).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        res_proc = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={
                "text": "Sharma Traders ko 15 Philips 18W cool white panel bhejo",
                "audio_derived": True,
                "audio_uncertain": True,
            },
        )
        assert res_proc.status_code == 200, res_proc.text
        data = res_proc.json()
        assert data["step"] == "CLARIFICATION"
        assert data["can_confirm"] is False
        assert data["draft"]["items"][0]["quantity_needs_review"] is True
        draft_id = data["draft"]["draft_id"]

        # Both /voice/drafts/{id}/confirm and /orders must block unverified audio quantities
        res_conf_block = client.post(
            f"/api/v1/voice/drafts/{draft_id}/confirm",
            headers=headers,
            json={"expected_version": data["draft"]["version"]},
        )
        assert res_conf_block.status_code == 400
        assert "verification" in res_conf_block.json()["detail"].lower()

        res_ord_block = client.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "customer_id": data["draft"]["customer_id"],
                "warehouse_id": data["draft"]["warehouse_id"],
                "items": [
                    {
                        "product_id": data["draft"]["items"][0]["product_id"],
                        "quantity": data["draft"]["items"][0]["quantity"],
                        "pack_units": "PCS",
                    }
                ],
                "draft_id": draft_id,
            },
        )
        assert res_ord_block.status_code == 400

        # Explicit operator verification clears quantity_needs_review and unlocks confirmation
        res_verify = client.post(
            f"/api/v1/voice/drafts/{draft_id}/items/0/verify",
            headers=headers,
            json={"expected_version": data["draft"]["version"], "quantity": 15, "pack_units": "PCS"},
        )
        assert res_verify.status_code == 200, res_verify.text
        ver_body = res_verify.json()
        assert ver_body["can_confirm"] is True
        assert ver_body["draft"]["items"][0]["quantity_needs_review"] is False

        res_confirm = client.post(
            f"/api/v1/voice/drafts/{draft_id}/confirm",
            headers=headers,
            json={"expected_version": ver_body["draft"]["version"]},
        )
        assert res_confirm.status_code == 200, res_confirm.text
        assert res_confirm.json()["items"][0]["quantity"] == 15


def test_customer_ambiguity_preserves_parsed_items_and_audio_review_flag():
    _setup_tenant("OPT02-CUSTAMB", username="opt02-cust")
    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "opt02-cust", "pin": "1234"}).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        res = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={
                "text": "Sharma ko 25 Philips 18W cool white panel bhejo",
                "audio_derived": True,
                "audio_uncertain": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["step"] == "CLARIFICATION"
        cust_opts = [c for c in body["clarifications"] if c["field"] == "customer"]
        assert len(cust_opts) == 2
        assert len(body["draft"]["items"]) == 1
        assert body["draft"]["items"][0]["quantity"] == 25
        assert body["draft"]["items"][0]["quantity_needs_review"] is True

        # Selecting customer must keep quantity_needs_review until explicitly verified
        res_pick = client.post(
            "/api/v1/voice/apply-clarification",
            headers=headers,
            json={
                "field": "customer",
                "value": cust_opts[0]["value"],
                "draft": body["draft"],
                "expected_version": body["draft"]["version"],
            },
        )
        assert res_pick.status_code == 200
        pick_body = res_pick.json()
        assert pick_body["draft"]["items"][0]["quantity"] == 25
        assert pick_body["draft"]["items"][0]["quantity_needs_review"] is True
        assert pick_body["can_confirm"] is False


def test_bounded_ai_semaphore_limits_concurrent_executions():
    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_work():
        nonlocal active, peak
        with semantic_matcher._INFERENCE_SEMAPHORE:
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1

    threads = [threading.Thread(target=fake_work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak <= 2


def test_comma_customer_lighthouse_and_conversational_fixes():
    dist_id, _, _, _, _, _ = _setup_tenant("OPT02-PARSE", username="opt02-parse")
    with database.SessionLocal.begin() as db:
        db.add(Customer(
            distributor_id=dist_id,
            code="OPT02-PARSE-G",
            name="Gupta Light House",
            alias_names="gupta lighthouse",
            phone="9999990099",
            credit_limit=Decimal("500000"),
            outstanding_balance=Decimal("0"),
            tier="A",
        ))
        db.add(Warehouse(
            distributor_id=dist_id,
            code="NOIDA",
            name="Noida Depot",
            city="Noida",
            address="Sector 63 Noida",
        ))

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"username": "opt02-parse", "pin": "1234"}).json()["token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # 1. "Gupta Lighthouse, Co. 50 Philips 18W, Cool White Panel, Chahieh" merges comma attributes cleanly
        r1 = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={"text": "Gupta Lighthouse, Co. 50 Philips 18W, Cool White Panel, Chahieh"},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["draft"]["customer_name"] == "Gupta Light House"
        assert len(b1["draft"]["items"]) == 1
        assert b1["draft"]["items"][0]["sku"] == "PHIL-18W-CW-PNL"
        assert b1["draft"]["items"][0]["quantity"] == 50

        # 2. "aur bhejo" appends without wiping existing line items
        r2 = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={
                "text": "10 Havells 36W cool white batten aur bhejo",
                "draft_id": b1["draft"]["draft_id"],
                "expected_version": b1["draft"]["version"],
            },
        )
        assert r2.status_code == 200
        assert len(r2.json()["draft"]["items"]) == 2

        # 3. "Bawana nahi, Noida depot se bhejo" switches warehouse respecting negation
        r3 = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={
                "text": "Bawana nahi, Noida depot se bhejo",
                "draft_id": r2.json()["draft"]["draft_id"],
                "expected_version": r2.json()["draft"]["version"],
            },
        )
        assert r3.status_code == 200
        assert r3.json()["draft"]["warehouse_code"] == "NOIDA"
        assert len(r3.json()["draft"]["items"]) == 2

        # 4. "Last line cancel karo" removes only last item, not the whole order
        r4 = client.post(
            "/api/v1/voice/process",
            headers=headers,
            json={
                "text": "Last line cancel karo",
                "draft_id": r3.json()["draft"]["draft_id"],
                "expected_version": r3.json()["draft"]["version"],
            },
        )
        assert r4.status_code == 200
        assert r4.json()["intent"] == "REMOVE_ITEM"
        assert len(r4.json()["draft"]["items"]) == 1
        assert r4.json()["draft"]["items"][0]["sku"] == "PHIL-18W-CW-PNL"
