import pytest
from fastapi.testclient import TestClient
from app.core.config import Settings, validate_runtime_security
from app.core.database import SessionLocal
from app.main import app
from app.models.models import AuditLog, User
from app.seed_data import seed_database
from tests.conftest import login_headers

client = TestClient(app)


def test_unauthenticated_protected_endpoints_rejected():
    seed_database()
    protected = [
        ("GET", "/api/v1/dashboard/stats"),
        ("GET", "/api/v1/orders"),
        ("GET", "/api/v1/orders/audit-logs"),
        ("POST", "/api/v1/orders"),
        ("POST", "/api/v1/voice/process"),
        ("GET", "/api/v1/inventory"),
        ("POST", "/api/v1/inventory/adjust"),
        ("GET", "/api/v1/customers"),
        ("GET", "/api/v1/approvals"),
        ("POST", "/api/v1/approvals/action"),
        ("GET", "/api/v1/tally/queue"),
        ("POST", "/api/v1/tally/sync"),
        ("GET", "/api/v1/settings/warehouses"),
        ("POST", "/api/v1/onboarding/reset-to-empty"),
    ]
    for method, path in protected:
        res = client.request(method, path)
        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"


def test_rbac_role_boundaries_and_spoofed_user_id_ignored():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")
    acct_headers = login_headers(client, "accountant", "5678")

    # Operator blocked from Owner/Accountant actions
    assert client.post("/api/v1/inventory/adjust", headers=op_headers, json={"product_id": 1, "warehouse_id": 1, "on_hand_delta": 1}).status_code == 403
    assert client.post("/api/v1/approvals/action", headers=op_headers, json={"approval_id": 1, "action": "APPROVE", "owner_pin": "9999"}).status_code == 403
    assert client.post("/api/v1/onboarding/reset-to-empty", headers=op_headers).status_code == 403
    assert client.post("/api/v1/tally/sync", headers=op_headers, json={"queue_id": 1}).status_code == 403
    assert client.get("/api/v1/orders/audit-logs", headers=op_headers).status_code == 403

    # Accountant is read-only for orders/voice/inventory adjustments
    assert client.post("/api/v1/voice/process", headers=acct_headers, json={"text": "hello"}).status_code == 403
    assert client.post("/api/v1/inventory/adjust", headers=acct_headers, json={"product_id": 1, "warehouse_id": 1, "on_hand_delta": 1}).status_code == 403
    assert client.get("/api/v1/tally/queue", headers=acct_headers).status_code == 200

    # Spoofed ?user_id=2 cannot override acting authenticated operator (id=1)
    db = SessionLocal()
    op_user = db.query(User).filter(User.username == "operator").first()
    db.close()
    res = client.post(
        "/api/v1/orders?user_id=2",
        headers=op_headers,
        json={
            "customer_id": 1,
            "warehouse_id": 1,
            "items": [{"product_id": 1, "quantity": 1, "pack_units": "PCS", "unit_price": "240.00", "total_price": "240.00", "gst_amount": "43.20"}],
        },
    )
    assert res.status_code == 200
    assert res.json()["created_by_id"] == op_user.id


def test_session_revocation_throttling_and_hashed_credentials():
    seed_database()
    db = SessionLocal()
    users = db.query(User).all()
    for u in users:
        assert u.pin_hash.startswith("$argon2id$")
    db.close()

    # Public directory never exposes pin or pin_hash
    directory = client.get("/api/v1/auth/users").json()
    for entry in directory:
        assert "pin" not in entry
        assert "pin_hash" not in entry

    # Logout revokes token
    headers = login_headers(client, "operator", "1234")
    assert client.get("/api/v1/auth/verify", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/verify", headers=headers).status_code == 401

    # Login throttling after 5 failed attempts
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"username": "operator", "pin": "0000"})
        assert r.status_code == 401
    throttled = client.post("/api/v1/auth/login", json={"username": "operator", "pin": "1234"})
    assert throttled.status_code == 429


def test_production_secret_validation_and_audit_log_preserved_on_reset(monkeypatch):
    seed_database()
    owner_headers = login_headers(client, "owner", "9999")

    # Production config rejects weak default secret
    prod_cfg = Settings(APP_ENV="production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_runtime_security(prod_cfg)

    # Production config rejects destructive demo reset
    from app.api.endpoints import onboarding as onboarding_ep
    monkeypatch.setattr(onboarding_ep.settings, "APP_ENV", "production")
    res_prod = client.post("/api/v1/onboarding/reset-to-empty", headers=owner_headers)
    assert res_prod.status_code == 403
    monkeypatch.setattr(onboarding_ep.settings, "APP_ENV", "test")

    # Reset in test env preserves immutable AuditLog and restores seed after
    db = SessionLocal()
    logs_before = db.query(AuditLog).count()
    db.close()
    res_reset = client.post("/api/v1/onboarding/reset-to-empty", headers=owner_headers)
    assert res_reset.status_code == 200
    db = SessionLocal()
    logs_after = db.query(AuditLog).count()
    db.close()
    assert logs_after == logs_before + 1

    # Re-seed for downstream tests
    seed_database()
