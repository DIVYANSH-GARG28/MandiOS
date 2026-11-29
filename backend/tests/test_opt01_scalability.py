import asyncio
from contextlib import ExitStack, closing
from decimal import Decimal
import sqlite3

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core import database
from app.core.config import settings
from app.core.security import hash_pin
from app.main import ApiAdmission, app
from app.models.models import Customer, Distributor, Inventory, Product, User, Warehouse


def test_tally_preserves_retryable_database_errors(monkeypatch):
    with database.SessionLocal.begin() as db:
        dist = Distributor(code="OPT01-TALLY-TIMEOUT", name="Tally timeout fixture")
        db.add(dist)
        db.flush()
        db.add(User(
            distributor_id=dist.id, username="opt01-tally", full_name="Test accountant",
            role="accountant", pin_hash=hash_pin("1234"),
        ))

    def checkout_unavailable(*_args, **_kwargs):
        raise PoolTimeout("pool exhausted")

    monkeypatch.setattr("app.api.endpoints.tally.process_tally_queue_item", checkout_unavailable)
    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"username": "opt01-tally", "pin": "1234"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        response = client.post("/api/v1/tally/sync", headers=headers, json={"queue_id": 1})
        assert response.status_code == 503 and response.headers["Retry-After"] == "1"


def test_broad_voice_match_uses_distinguishing_attributes_from_the_full_catalog(monkeypatch):
    monkeypatch.setattr("app.services.catalog_matcher.MAX_MATCH_CANDIDATES", 2)
    with database.SessionLocal.begin() as db:
        dist = Distributor(code="OPT01-BROAD-CATALOG", name="Broad catalog fixture")
        db.add(dist)
        db.flush()
        db.add_all([
            User(distributor_id=dist.id, username="opt01-broad", full_name="Order operator", role="operator", pin_hash=hash_pin("1234")),
            Customer(distributor_id=dist.id, code="C-1", name="Kapoor Traders", phone="0000"),
            Warehouse(distributor_id=dist.id, code="WH-BROAD", name="Warehouse", address="Test"),
        ])
        for index, brand in enumerate(("Philips", "Philips", "Philips", "Wipro")):
            db.add(Product(
                distributor_id=dist.id, sku=f"SKU-BROAD-{index}", brand=brand, category="Panel Light",
                model_name=f"Panel {index}", wattage=18, color_cct="Cool White", base_price=Decimal("40"),
            ))

    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"username": "opt01-broad", "pin": "1234"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        draft = client.post("/api/v1/voice/process", headers=headers, json={"text": "Kapoor Traders ko 10 panel lights bhejo"}).json()
        assert draft["step"] == "CLARIFICATION"
        assert draft["draft"]["items"][0]["product_id"] is None
        assert {option["value"] for option in draft["clarifications"] if option["field"] == "attribute_brand"} == {"Philips", "Wipro"}
        response = client.post("/api/v1/voice/apply-clarification", headers=headers, json={
            "field": "attribute_brand", "value": "Philips", "draft": draft["draft"], "item_index": 0,
        })
        assert response.status_code == 200
        assert response.json()["step"] == "CLARIFICATION"
        assert response.json()["draft"]["items"][0]["product_id"] is None


def test_stock_dashboard_and_customer_keysets_are_bounded_and_tenant_scoped():
    with database.SessionLocal.begin() as db:
        dist = Distributor(code="OPT01-PAGES", name="Pagination fixture")
        other = Distributor(code="OPT01-PAGES-OTHER", name="Other tenant")
        db.add_all([dist, other])
        db.flush()
        db.add(User(distributor_id=dist.id, username="opt01-paged", full_name="Page Operator", role="operator", pin_hash=hash_pin("1234")))
        warehouse = Warehouse(distributor_id=dist.id, code="WH-PAGES", name="Test warehouse", address="Test")
        db.add(warehouse)
        db.flush()
        for index in range(13):
            product = Product(distributor_id=dist.id, sku=f"PAGE-{index:02}", brand="Light", category="Panel", model_name=f"Model {index}", base_price=Decimal("40"), reorder_level=10)
            db.add(product)
            db.flush()
            db.add(Inventory(distributor_id=dist.id, product_id=product.id, warehouse_id=warehouse.id, on_hand=index))
        # Duplicate sort values ensure the cursor uses the ID as its tie-breaker.
        for index in range(3):
            db.add(Customer(distributor_id=dist.id, code=f"C-{index}", name="Same name", phone=str(index)))
        db.add(Customer(distributor_id=other.id, code="C-OTHER", name="Same name", phone="hidden"))

    statements = []

    def record(_connection, _cursor, statement, *_args):
        statements.append(statement)

    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"username": "opt01-paged", "pin": "1234"})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        event.listen(database.engine, "before_cursor_execute", record)
        try:
            response = client.get("/api/v1/inventory", params={"limit": 5}, headers=headers)
            assert response.status_code == 200
            assert len(statements) == 3  # revocation lookup, authenticated user, inventory page
            assert len(response.json()) == 5
            page_two = client.get("/api/v1/inventory", params={"limit": 5, "cursor": response.headers["X-Next-Cursor"]}, headers=headers)
            assert {row["id"] for row in response.json()}.isdisjoint(row["id"] for row in page_two.json())
            filtered = client.get("/api/v1/inventory", params={"limit": 5, "search": "PAGE-12"}, headers=headers)
            assert [row["product_sku"] for row in filtered.json()] == ["PAGE-12"]
            assert "X-Next-Cursor" not in filtered.headers
            assert client.get("/api/v1/inventory", params={"limit": 201}, headers=headers).status_code == 422

            statements.clear()
            stats = client.get("/api/v1/dashboard/stats", headers=headers)
            assert stats.status_code == 200
            assert len(statements) == 10  # 2 auth and 8 dashboard queries, independent of row count
            assert stats.json()["low_stock_count"] == 10
            assert len(stats.json()["low_stock_items"]) == 5
            assert stats.json()["warehouse_stats"][0]["total_available_units"] == sum(range(13))

            first = client.get("/api/v1/customers", params={"limit": 2, "search": "Same name"}, headers=headers)
            last = client.get("/api/v1/customers", params={"limit": 2, "search": "Same name", "cursor": first.headers["X-Next-Cursor"]}, headers=headers)
            assert [row["phone"] for row in first.json() + last.json()] == ["0", "1", "2"]
            assert "X-Next-Cursor" not in last.headers
        finally:
            event.remove(database.engine, "before_cursor_execute", record)

        with ExitStack() as checkouts:
            for _ in range(settings.DB_POOL_SIZE):
                checkouts.enter_context(database.engine.connect())
            overloaded = client.get("/api/v1/auth/verify", headers=headers)
            assert overloaded.status_code == 503
            assert overloaded.headers["Retry-After"] == "1"
            assert client.get("/health").status_code == 200
        assert client.get("/api/v1/auth/verify", headers=headers).status_code == 200


@pytest.mark.asyncio
async def test_admission_returns_503_and_releases_capacity_after_spike(monkeypatch):
    monkeypatch.setattr(settings, "API_MAX_IN_FLIGHT", 1)
    monkeypatch.setattr(settings, "API_MAX_WAITERS", 1)
    monkeypatch.setattr(settings, "API_QUEUE_TIMEOUT_SECONDS", 0.05)
    local = FastAPI()
    local.add_middleware(ApiAdmission)
    entered, release = asyncio.Event(), asyncio.Event()

    @local.get("/api/v1/hold")
    async def hold():
        entered.set()
        await release.wait()
        return {"ok": True}

    @local.get("/health")
    async def health():
        return {"ok": True}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=local), base_url="http://test") as client:
        active = asyncio.create_task(client.get("/api/v1/hold"))
        await asyncio.wait_for(entered.wait(), 1)
        queued = asyncio.create_task(client.get("/api/v1/hold"))
        await asyncio.sleep(0)
        surplus = await client.get("/api/v1/hold")
        assert surplus.status_code == 503 and surplus.headers["Retry-After"] == "1"
        assert (await asyncio.wait_for(client.get("/health"), 1)).status_code == 200
        assert (await asyncio.wait_for(queued, 1)).status_code == 503
        release.set()
        assert (await active).status_code == 200
        assert (await client.get("/api/v1/hold")).status_code == 200


def test_wal_checkpoint_preserves_active_reader_and_truncates_after_release(tmp_path, monkeypatch):
    path = tmp_path / "opt01-checkpoint.sqlite"
    monkeypatch.setattr(database, "_sqlite_file", path)
    monkeypatch.setattr(settings, "SQLITE_WAL_CHECKPOINT_BYTES", 1)
    with closing(sqlite3.connect(path, isolation_level=None)) as writer, closing(sqlite3.connect(path, isolation_level=None)) as reader:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE fixture (id INTEGER PRIMARY KEY, note TEXT)")
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM fixture").fetchone() == (0,)
        writer.executemany("INSERT INTO fixture(note) VALUES (?)", [("z" * 4096,)] * 20)
        wal = path.with_name(path.name + "-wal")
        database.checkpoint_sqlite_wal()
        assert wal.stat().st_size > 0
        assert reader.execute("SELECT count(*) FROM fixture").fetchone() == (0,)
        reader.execute("ROLLBACK")
        database.checkpoint_sqlite_wal()
        assert wal.stat().st_size == 0
        assert writer.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert writer.execute("SELECT count(*) FROM fixture").fetchone() == (20,)
