from fastapi.testclient import TestClient
from sqlalchemy import text
from app.main import app
from app.core.database import engine
from app.seed_data import seed_database
from tests.conftest import login_headers

client = TestClient(app)


def test_sqlite_wal_mode():
    with engine.connect() as conn:
        res = conn.execute(text("PRAGMA journal_mode")).scalar()
        assert res.lower() == "wal"
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk == 1


def test_csv_templates_download():
    seed_database()
    owner_headers = login_headers(client, "owner", "9999")

    res = client.get("/api/v1/onboarding/templates/products.csv", headers=owner_headers)
    assert res.status_code == 200
    assert "sku,brand,category,model_name" in res.text

    res = client.get("/api/v1/onboarding/templates/customers.csv", headers=owner_headers)
    assert res.status_code == 200
    assert "code,name,phone,gstin" in res.text

    res = client.get("/api/v1/onboarding/templates/inventory.csv", headers=owner_headers)
    assert res.status_code == 200
    assert "product_sku,warehouse_code,on_hand" in res.text


def test_onboarding_status_and_sample_load():
    seed_database()
    owner_headers = login_headers(client, "owner", "9999")
    res = client.post("/api/v1/onboarding/load-sample-catalog", headers=owner_headers)
    assert res.status_code == 200

    status = client.get("/api/v1/onboarding/status", headers=owner_headers).json()
    assert status["is_setup_complete"] is True
    assert status["products_count"] >= 100
    assert status["customers_count"] >= 20
    assert status["warehouses_count"] >= 3


def test_csv_product_import():
    seed_database()
    owner_headers = login_headers(client, "owner", "9999")
    csv_content = """sku,brand,category,model_name,wattage,color_cct,pack_size,base_price,gst_rate,reorder_level,aliases
TEST-SKU-01,Wipro,Panel Light,EdgeLite LED Panel 15W,15,Cool White,20,180.00,18.00,40,wipro edgelite
TEST-SKU-02,Crompton,Batten Light,LaserRay 20W Batten,20,Cool White,25,210.00,18.00,30,crompton batten
"""
    files = {"file": ("test_products.csv", csv_content, "text/csv")}
    res = client.post("/api/v1/onboarding/import/products", headers=owner_headers, files=files)
    assert res.status_code == 200
    data = res.json()
    assert data["entity"] == "Products"
    assert data["imported_count"] >= 0
