import time
from fastapi.testclient import TestClient
from app.main import app
from app.seed_data import seed_database
from app.models.models import Order, Customer, Product, Inventory

def test_full_e2e_mandatory_demonstration():
    # Ensure fresh seed state
    seed_database()
    client = TestClient(app)

    # 1. Health check
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # 2. Step 1: Start / Greeting
    # User taps mic or triggers greeting -> "Namaste! Apna order boliye."
    # 3. Step 2: Instruction with ambiguous SKU
    # User says: "Sharma Traders ke liye 50 Philips 18 watt panels ka order banao, Bawana godown se."
    # (Notice: CCT is not specified, so system must ask for Warm White vs Cool White)
    res = client.post("/api/v1/voice/process", json={
        "text": "Sharma Traders ke liye 50 Philips 18 watt panels ka order banao, Bawana godown se.",
        "user_id": 1
    })
    assert res.status_code == 200
    data = res.json()
    assert data["step"] == "CLARIFICATION"
    assert "Warm White chahiye ya Cool White" in data["speech_response"]
    assert len(data["clarifications"]) >= 2

    # Step 3: Clarification answered: "Cool White"
    # Find Cool White option value
    cw_opt = next(c for c in data["clarifications"] if "Cool White" in c["label"])
    res_clarify = client.post("/api/v1/voice/apply-clarification", json={
        "field": "product",
        "value": cw_opt["value"],
        "draft": data["draft"],
        "user_id": 1
    })
    assert res_clarify.status_code == 200
    clarify_data = res_clarify.json()

    # Step 4: Validation
    # Exact SKU resolved, available stock checked, customer pricing and credit verified
    assert clarify_data["step"] == "VALIDATED"
    assert clarify_data["validation_passed"] is True
    assert "50 pieces available hain" in clarify_data["speech_response"]
    assert "Credit verified hai" in clarify_data["speech_response"]
    assert clarify_data["stock_validation"]["is_sufficient"] is True
    assert clarify_data["credit_validation"]["is_breached"] is False
    assert clarify_data["can_confirm"] is True

    # Step 5: Review
    # User says "Haan, confirm karo"
    res_review = client.post("/api/v1/voice/process", json={
        "text": "Haan, confirm karo",
        "existing_draft": clarify_data["draft"],
        "user_id": 1
    })
    assert res_review.status_code == 200
    review_data = res_review.json()
    assert review_data["step"] == "REVIEW"
    assert "Confirm Order" in review_data["speech_response"]

    # Step 6: Physical Confirmation (Speech alone must NEVER execute financial transactions)
    # Physical Confirm Order button executes the order
    order_payload = {
        "customer_id": review_data["draft"]["customer_id"],
        "warehouse_id": review_data["draft"]["warehouse_id"],
        "items": [
            {
                "product_id": review_data["draft"]["items"][0]["product_id"],
                "quantity": review_data["draft"]["items"][0]["quantity"],
                "pack_units": review_data["draft"]["items"][0]["pack_units"],
                "unit_price": review_data["draft"]["items"][0]["unit_price"],
                "total_price": review_data["draft"]["items"][0]["total_price"],
                "gst_amount": review_data["draft"]["items"][0]["gst_amount"]
            }
        ],
        "voice_transcript": "Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao",
        "idempotency_key": f"E2E-TEST-ORDER-{time.time()}"
    }

    res_create = client.post("/api/v1/orders?user_id=1", json=order_payload)
    assert res_create.status_code == 200
    created_order = res_create.json()
    assert created_order["order_number"].startswith("SO-2026-")
    assert created_order["status"] == "CONFIRMED"

    # Step 7: Simulate Tally Sync
    # Check Tally queue has this order
    res_tally = client.get("/api/v1/tally/queue")
    assert res_tally.status_code == 200
    queue_items = res_tally.json()
    target_queue_item = next(q for q in queue_items if q["order_id"] == created_order["id"])
    assert target_queue_item["status"] == "PENDING"
    assert "<VOUCHERTYPENAME>Sales Order</VOUCHERTYPENAME>" in target_queue_item["tally_xml"]

    # Execute simulated sync
    res_sync = client.post("/api/v1/tally/sync", json={
        "queue_id": target_queue_item["id"],
        "simulate_failure": False
    })
    assert res_sync.status_code == 200
    sync_res = res_sync.json()
    assert sync_res["success"] is True
    assert sync_res["status"] == "SYNCED"

    # Step 8: Verify Dashboard reflects actual DB records and audit history
    res_dash = client.get("/api/v1/dashboard/stats")
    assert res_dash.status_code == 200
    dash_data = res_dash.json()
    assert dash_data["total_orders_count"] > 0
    assert any(a["entity_type"] == "TALLY" for a in dash_data["recent_audits"])
