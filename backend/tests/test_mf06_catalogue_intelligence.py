from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.models.models import Customer, Product
from app.seed_data import seed_database
from tests.conftest import login_headers

client = TestClient(app)


def test_devanagari_and_phonetic_normalization():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    res = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={
            "text": "शर्मा ट्रेडर्स के लिए ५० पिलिप्स १८ वॉट कूल व्हाइट पैनल बवाना गोदाम से",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["step"] == "VALIDATED"
    assert "Sharma Traders" in data["draft"]["customer_name"]
    assert data["draft"]["warehouse_code"] == "BAWANA"
    assert data["draft"]["items"][0]["sku"] == "PHIL-18W-CW-PNL"
    assert data["draft"]["items"][0]["quantity"] == 50


def test_underspecified_never_guesses_and_progressive_clarification():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    # Underspecified: "Sharma Traders ke liye 50 LED panel lights" -> MUST ask brand, NEVER invent Philips 18W
    r1 = client.post(
        "/api/v1/voice/process",
        headers=op_headers,
        json={"text": "Sharma Traders ke liye 50 LED panel lights"},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["step"] == "CLARIFICATION"
    assert "Philips 18W" not in d1["speech_response"]
    assert "Kaunsa brand chahiye" in d1["speech_response"]
    assert any(opt["field"] == "attribute_brand" for opt in d1["clarifications"])
    assert d1["draft"]["items"][0]["resolved"] is False

    # Select brand "Philips" via /voice/apply-clarification -> narrows down without losing qty=50
    phil_opt = next(opt for opt in d1["clarifications"] if opt["value"] == "Philips")
    r2 = client.post(
        "/api/v1/voice/apply-clarification",
        headers=op_headers,
        json={
            "field": phil_opt["field"],
            "value": phil_opt["value"],
            "draft": d1["draft"],
            "item_index": phil_opt.get("item_index"),
        },
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["step"] == "CLARIFICATION"

    # Follow progressive clarification (wattage if WATTAGE_AMBIGUOUS, then CCT if CCT_AMBIGUOUS)
    curr = d2
    if any(opt["field"] == "attribute_wattage" for opt in curr["clarifications"]):
        watt_opt = next(opt for opt in curr["clarifications"] if opt["value"] == 18)
        rw = client.post(
            "/api/v1/voice/apply-clarification",
            headers=op_headers,
            json={
                "field": watt_opt["field"],
                "value": watt_opt["value"],
                "draft": curr["draft"],
                "item_index": watt_opt.get("item_index"),
            },
        )
        assert rw.status_code == 200, rw.text
        curr = rw.json()

    assert curr["step"] == "CLARIFICATION"
    assert any(opt["field"] == "product" and "Cool White" in opt["label"] for opt in curr["clarifications"])
    cct_opt = next(opt for opt in curr["clarifications"] if "Cool White" in opt["label"])

    r_final = client.post(
        "/api/v1/voice/apply-clarification",
        headers=op_headers,
        json={
            "field": cct_opt["field"],
            "value": cct_opt["value"],
            "draft": curr["draft"],
            "item_index": cct_opt.get("item_index"),
        },
    )
    assert r_final.status_code == 200, r_final.text
    final_data = r_final.json()
    assert final_data["step"] == "VALIDATED"
    assert final_data["draft"]["items"][0]["sku"] == "PHIL-18W-CW-PNL"
    assert final_data["draft"]["items"][0]["quantity"] == 50


def test_customer_history_ranking_without_overriding_explicit_attributes():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")
    db = SessionLocal()
    try:
        cust = db.query(Customer).filter(Customer.code == "CUST-001").first()
        hav_panel = db.query(Product).filter(Product.brand == "Havells", Product.category.ilike("%Panel%")).first()
        other_prod = db.query(Product).filter(Product.brand != hav_panel.brand).first()
        assert cust is not None and hav_panel is not None and other_prod is not None

        # Place an order for Sharma Traders buying 5 Havells panels so customer affinity favors Havells
        r_ord = client.post(
            "/api/v1/orders",
            headers=op_headers,
            json={
                "customer_id": cust.id,
                "warehouse_id": 1,
                "items": [{"product_id": hav_panel.id, "quantity": 5, "pack_units": "PCS"}],
            },
        )
        assert r_ord.status_code == 200, r_ord.text

        # Query customer purchase history endpoint
        r_hist = client.get(f"/api/v1/customers/{cust.id}/history", headers=op_headers)
        assert r_hist.status_code == 200
        hist = r_hist.json()
        assert hist["total_orders"] >= 1
        assert any(s["product_id"] == hav_panel.id for s in hist["frequent_skus"])

        # Explicit other-brand SKU specification MUST NOT be overridden by Havells purchase history!
        explicit_text = f"Sharma Traders ke liye 10 {other_prod.sku} ka order banao"
        r_exp = client.post("/api/v1/voice/process", headers=op_headers, json={"text": explicit_text})
        assert r_exp.status_code == 200
        assert r_exp.json()["draft"]["items"][0]["sku"] == other_prod.sku

        # Unknown SKU must be blocked cleanly
        r_unk = client.post(
            "/api/v1/voice/process",
            headers=op_headers,
            json={"text": "Sharma Traders ke liye 10 Acme Quantum 99W Light"},
        )
        assert r_unk.status_code == 200
        assert r_unk.json()["step"] == "FAILED"
    finally:
        db.close()


def test_csv_preview_and_upsert_preserves_data():
    seed_database()
    owner_headers = login_headers(client, "owner", "9999")

    csv_body = (
        "sku,brand,category,model_name,wattage,color_cct,pack_size,base_price,gst_rate,reorder_level,aliases\n"
        "PHIL-18W-CW-PNL,Philips,Panel Light,UltraSlim Square LED Panel 18W,18,Cool White,20,255.00,18.00,50,updated alias\n"
        "MF06-NEW-SKU-01,Orient,Panel Light,Orient 15W Slim Panel,15,Cool White,20,195.00,18.00,25,orient panel\n"
    )

    # Preview mode must NOT persist price changes or insert rows
    r_prev = client.post(
        "/api/v1/onboarding/import/products?preview=true&upsert=true",
        headers=owner_headers,
        files={"file": ("products.csv", csv_body, "text/csv")},
    )
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["preview"] is True
    assert prev["updated_count"] == 1
    assert prev["imported_count"] == 1
    assert len(prev["preview_rows"]) == 2

    db = SessionLocal()
    try:
        assert db.query(Product).filter(Product.sku == "MF06-NEW-SKU-01").first() is None
        orig_phil = db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").first()
        orig_price = orig_phil.base_price

        # Real upsert commits updates & inserts cleanly
        r_up = client.post(
            "/api/v1/onboarding/import/products?preview=false&upsert=true",
            headers=owner_headers,
            files={"file": ("products.csv", csv_body, "text/csv")},
        )
        assert r_up.status_code == 200
        up = r_up.json()
        assert up["updated_count"] == 1
        assert up["imported_count"] == 1

        db.expire_all()
        assert db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").first().base_price == Decimal("255.00")
        assert db.query(Product).filter(Product.sku == "MF06-NEW-SKU-01").first() is not None

        # Restore original price so subsequent tests stay deterministic
        db.query(Product).filter(Product.sku == "PHIL-18W-CW-PNL").update({"base_price": orig_price})
        db.commit()
    finally:
        db.close()


def test_semantic_matcher_ranks_without_silent_guesses():
    from app.services.catalog_matcher import CatalogMatcher
    from app.services.semantic_matcher import rank_products_semantically

    seed_database()
    db = SessionLocal()
    try:
        prods = db.query(Product).filter(Product.distributor_id == 1, Product.is_active == True).all()
        ranked = rank_products_semantically(1, "chhat mein lagane wali slim panel", prods, top_k=3)
        assert len(ranked) == 3
        assert any("panel" in (p.category or "").lower() or "panel" in (p.model_name or "").lower() for _, p in ranked)

        # Ensure ambiguous colloquial query never silently resolves a missing brand in CatalogMatcher
        matcher = CatalogMatcher(db, distributor_id=1)
        prod, opts, reason = matcher.match_product("flood light")
        assert prod is None
        assert reason in ("BRAND_AMBIGUOUS", "WATTAGE_AMBIGUOUS", "CCT_AMBIGUOUS", "NOT_FOUND")
    finally:
        db.close()
