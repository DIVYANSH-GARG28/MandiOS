import asyncio
from decimal import Decimal
import io
import math
import struct
import time
import wave
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_pin
from app.main import app
from app.models.models import Customer, Distributor, Inventory, Product, User, Warehouse
from app.seed_data import seed_database
from app.services.speech_service import (
    SpeechProvider,
    SpeechTranscriptionResult,
    set_speech_provider_for_tests,
)
from tests.conftest import login_headers

client = TestClient(app)


def _tone_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        samples = bytearray()
        for i in range(4000):
            samples.extend(struct.pack("<h", int(7000 * math.sin(2.0 * math.pi * 440.0 * i / 16000))))
        wf.writeframes(bytes(samples))
    return buf.getvalue()


def test_mr07_cross_tenant_and_missing_order_cancel_uniform_404():
    seed_database()
    db = SessionLocal()
    try:
        dist_b = db.query(Distributor).filter(Distributor.code == "MR07-B").first()
        if not dist_b:
            dist_b = Distributor(code="MR07-B", name="MR07 Tenant B", city="Noida", state="UP")
            db.add(dist_b)
            db.flush()
            db.add(User(distributor_id=dist_b.id, username="mr07_b_owner", full_name="Owner B", role="owner", pin_hash=hash_pin("8888")))
            wh_b = Warehouse(distributor_id=dist_b.id, code="MAIN", name="Main B", city="Noida", address="Sec 63")
            cust_b = Customer(
                distributor_id=dist_b.id,
                code="CB-01",
                name="Beta Electricals",
                phone="9800001111",
                city="Noida",
                state="UP",
                credit_limit=Decimal("200000.00"),
                outstanding_balance=Decimal("0.00"),
                tier="A",
            )
            prod_b = Product(
                distributor_id=dist_b.id,
                sku="MR07-B-18W",
                brand="Philips",
                category="Panel Light",
                model_name="Panel B",
                wattage=18,
                pack_size=20,
                base_price=Decimal("200.00"),
                gst_rate=Decimal("18.00"),
            )
            db.add_all([wh_b, cust_b, prod_b])
            db.flush()
            db.add(Inventory(distributor_id=dist_b.id, warehouse_id=wh_b.id, product_id=prod_b.id, on_hand=100, reserved=0, damaged=0, blocked=0))
            db.commit()
        else:
            wh_b = db.query(Warehouse).filter(Warehouse.distributor_id == dist_b.id).first()
            cust_b = db.query(Customer).filter(Customer.distributor_id == dist_b.id).first()
            prod_b = db.query(Product).filter(Product.distributor_id == dist_b.id).first()
        b_wh_id, b_cust_id, b_prod_id = wh_b.id, cust_b.id, prod_b.id
    finally:
        db.close()

    hdr_a = login_headers(client, "operator", "1234")
    hdr_b = login_headers(client, "mr07_b_owner", "8888")

    ord_b = client.post(
        "/api/v1/orders",
        headers=hdr_b,
        json={
            "customer_id": b_cust_id,
            "warehouse_id": b_wh_id,
            "items": [{"product_id": b_prod_id, "quantity": 5, "pack_units": "PCS"}],
        },
    )
    assert ord_b.status_code == 200
    b_order_id = ord_b.json()["id"]

    # Missing order AND cross-tenant order MUST both return identical 404 (no 400 vs 404 oracle)
    r_missing = client.post("/api/v1/orders/999999/cancel", headers=hdr_a, json={"reason": "test"})
    r_cross = client.post(f"/api/v1/orders/{b_order_id}/cancel", headers=hdr_a, json={"reason": "probe"})
    assert r_missing.status_code == 404
    assert r_cross.status_code == 404
    assert r_missing.json() == r_cross.json() == {"detail": "Order not found"}


def test_mr07_auth_users_requires_auth_in_production_and_stays_tenant_scoped(monkeypatch: pytest.MonkeyPatch):
    seed_database()
    hdr_a = login_headers(client, "operator", "1234")

    # Simulate production runtime -> unauthenticated directory access rejected (401)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "ALLOW_DEMO_SEED", False)
    r_unauth = client.get("/api/v1/auth/users")
    assert r_unauth.status_code == 401

    # Authenticated caller sees ONLY own distributor users
    r_auth = client.get("/api/v1/auth/users", headers=hdr_a)
    assert r_auth.status_code == 200
    users_a = r_auth.json()
    assert len(users_a) >= 1
    assert all(u["distributor_id"] == 1 for u in users_a)


@pytest.mark.asyncio
async def test_mr07_ai_thread_offload_keeps_event_loop_responsive():
    seed_database()
    hdr_op = login_headers(client, "operator", "1234")
    wav = _tone_wav()

    class _SlowBlockingWhisper(SpeechProvider):
        def transcribe_file(self, audio_path: Path, language_hint=None) -> SpeechTranscriptionResult:
            time.sleep(0.35)
            return SpeechTranscriptionResult(
                transcript="Sharma Traders ke liye 10 Philips 18 watt cool white panels",
                language="hi",
                confidence=94.0,
                vad_speech_ratio=0.9,
                duration_ms=250,
                engine_latency_ms=350,
                provider="mock-slow-whisper",
                no_speech=False,
                retention_deleted=True,
            )

    set_speech_provider_for_tests(_SlowBlockingWhisper())
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            t0 = time.perf_counter()
            stt_task = asyncio.create_task(
                ac.post(
                    "/api/v1/voice/transcribe",
                    headers=hdr_op,
                    files={"file": ("slow.wav", wav, "audio/wav")},
                )
            )
            await asyncio.sleep(0.05)
            health_t0 = time.perf_counter()
            health_res = await ac.get("/health")
            health_ms = (time.perf_counter() - health_t0) * 1000.0
            stt_res = await stt_task
            total_s = time.perf_counter() - t0

        assert health_res.status_code == 200
        assert stt_res.status_code == 200
        # Healthcheck must NOT wait 350ms for synchronous Whisper sleep!
        assert health_ms < 150.0, f"/health blocked during AI inference ({health_ms:.1f}ms)"
        assert total_s >= 0.30
    finally:
        set_speech_provider_for_tests(None)
