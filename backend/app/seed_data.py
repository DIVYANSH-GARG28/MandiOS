import os
from decimal import Decimal
from sqlalchemy.orm import Session
from app.core.database import SessionLocal, engine, Base
from app.core.security import hash_pin
from app.models.models import Distributor, User, Warehouse, Customer, Product, Inventory, Order, OrderItem, TallyQueue, AuditLog

def seed_database():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # Ensure primary distributor exists
        dist = db.query(Distributor).filter(Distributor.code == "DELHI-NCR-01").first()
        if not dist:
            dist = Distributor(
                code="DELHI-NCR-01",
                name="Delhi NCR Primary Distributor",
                city="Delhi NCR",
                state="Delhi",
                gstin="07AAACM1234A1Z5",
            )
            db.add(dist)
            db.flush()

        # Check if already seeded for this distributor
        if db.query(Product).filter(Product.distributor_id == dist.id).count() >= 100:
            print("Database already seeded with 100+ SKUs.")
            return

        print("Seeding MandiFlow OS data...")

        # 1. Seed Demo Users with Argon2id hashed PINs (demo/dev only)
        users_data = [
            {"distributor_id": dist.id, "username": "operator", "full_name": "Rajesh Kumar", "role": "operator", "pin_hash": hash_pin(os.environ.get("DEMO_OPERATOR_PIN", "1234"))},
            {"distributor_id": dist.id, "username": "owner", "full_name": "Ramesh Sharma", "role": "owner", "pin_hash": hash_pin(os.environ.get("DEMO_OWNER_PIN", "9999"))},
            {"distributor_id": dist.id, "username": "accountant", "full_name": "Sunita Verma", "role": "accountant", "pin_hash": hash_pin(os.environ.get("DEMO_ACCOUNTANT_PIN", "5678"))},
        ]
        user_objs = []
        for u in users_data:
            user = db.query(User).filter(User.distributor_id == dist.id, User.username == u["username"]).first()
            if not user:
                user = User(**u)
                db.add(user)
                db.flush()
            user_objs.append(user)

        # 2. Seed 3 Warehouses
        warehouses_data = [
            {
                "code": "BAWANA",
                "name": "Bawana Industrial Godown",
                "city": "North Delhi",
                "address": "Plot 104, Sector 5, DSIIDC Industrial Area, Bawana, Delhi 110039",
                "contact_person": "Satish Yadav",
                "contact_phone": "+91 98110 23451"
            },
            {
                "code": "BHAGIRATH",
                "name": "Bhagirath Palace Main Hub",
                "city": "Central Delhi",
                "address": "Shop 42-B, Main Market, Bhagirath Palace, Chandni Chowk, Delhi 110006",
                "contact_person": "Manoj Gupta",
                "contact_phone": "+91 98111 87654"
            },
            {
                "code": "NOIDA",
                "name": "Noida Sector 63 Depot",
                "city": "Noida NCR",
                "address": "B-14, Sector 63, Noida, Uttar Pradesh 201301",
                "contact_person": "Deepak Tyagi",
                "contact_phone": "+91 98112 54321"
            }
        ]
        wh_objs = {}
        for w in warehouses_data:
            wh = db.query(Warehouse).filter(Warehouse.distributor_id == dist.id, Warehouse.code == w["code"]).first()
            if not wh:
                wh = Warehouse(distributor_id=dist.id, **w)
                db.add(wh)
                db.flush()
            wh_objs[w["code"]] = wh

        # 3. Seed 20 Customers across Delhi NCR
        customers_data = [
            {
                "code": "CUST-001",
                "name": "Sharma Traders",
                "alias_names": "sharma, sharma ji rohini, sharma bawana",
                "phone": "+91 98101 11223",
                "gstin": "07AAACS1429B1Z2",
                "city": "Rohini, Delhi",
                "credit_limit": Decimal("150000.00"),
                "outstanding_balance": Decimal("15000.00"),
                "tier": "A",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-002",
                "name": "Sharma Electricals",
                "alias_names": "sharma electrical, sharma bhagirath",
                "phone": "+91 98102 22334",
                "gstin": "07AAACS2429C1Z3",
                "city": "Chandni Chowk, Delhi",
                "credit_limit": Decimal("75000.00"),
                "outstanding_balance": Decimal("70000.00"),  # ₹70,000 + ₹12,000 > ₹75,000 limit -> breach!
                "tier": "B",
                "payment_terms": "7_days"
            },
            {
                "code": "CUST-003",
                "name": "Gupta Light House",
                "alias_names": "gupta lights, gupta ji, gupta electricals",
                "phone": "+91 98103 33445",
                "gstin": "07AAACG3429D1Z4",
                "city": "Lajpat Nagar, Delhi",
                "credit_limit": Decimal("250000.00"),
                "outstanding_balance": Decimal("45000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-004",
                "name": "Verma Electric Co",
                "alias_names": "verma ji, verma lights",
                "phone": "+91 98104 44556",
                "gstin": "07AAACV4429E1Z5",
                "city": "Karol Bagh, Delhi",
                "credit_limit": Decimal("100000.00"),
                "outstanding_balance": Decimal("20000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-005",
                "name": "Rajdhani Electric Corporation",
                "alias_names": "rajdhani, rajdhani lights",
                "phone": "+91 98105 55667",
                "gstin": "07AAACR5429F1Z6",
                "city": "Bhagirath Palace, Delhi",
                "credit_limit": Decimal("500000.00"),
                "outstanding_balance": Decimal("120000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-006",
                "name": "Aggarwal Lighting World",
                "alias_names": "aggarwal, aggarwal lights, aggarwal pitampura",
                "phone": "+91 98106 66778",
                "gstin": "07AAACA6429G1Z7",
                "city": "Pitampura, Delhi",
                "credit_limit": Decimal("180000.00"),
                "outstanding_balance": Decimal("60000.00"),
                "tier": "A",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-007",
                "name": "Krishna Cables & Lights",
                "alias_names": "krishna, krishna lights",
                "phone": "+91 98107 77889",
                "gstin": "07AAACK7429H1Z8",
                "city": "Janakpuri, Delhi",
                "credit_limit": Decimal("120000.00"),
                "outstanding_balance": Decimal("85000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-008",
                "name": "Metro Electricals & Hardware",
                "alias_names": "metro electricals, metro lights",
                "phone": "+91 98108 88990",
                "gstin": "09AAACM8429J1Z9",
                "city": "Sector 18, Noida",
                "credit_limit": Decimal("200000.00"),
                "outstanding_balance": Decimal("30000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-009",
                "name": "Bajaj Lighting Store",
                "alias_names": "bajaj store, bajaj lighting",
                "phone": "+91 98109 99001",
                "gstin": "07AAACB9429K1Z0",
                "city": "Daryaganj, Delhi",
                "credit_limit": Decimal("90000.00"),
                "outstanding_balance": Decimal("10000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-010",
                "name": "Laxmi Narayan Electricals",
                "alias_names": "laxmi electricals, laxmi ji",
                "phone": "+91 98110 00112",
                "gstin": "06AAACL0429L1Z1",
                "city": "Gurugram, Haryana",
                "credit_limit": Decimal("350000.00"),
                "outstanding_balance": Decimal("90000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-011",
                "name": "Singhal Electric & Sanitary",
                "alias_names": "singhal, singhal lights",
                "phone": "+91 98111 11223",
                "gstin": "07AAACS1429M1Z2",
                "city": "Shahdara, Delhi",
                "credit_limit": Decimal("80000.00"),
                "outstanding_balance": Decimal("5000.00"),
                "tier": "B",
                "payment_terms": "7_days"
            },
            {
                "code": "CUST-012",
                "name": "Bansal Power & Lighting",
                "alias_names": "bansal lights, bansal electricals",
                "phone": "+91 98112 22334",
                "gstin": "07AAACB2429N1Z3",
                "city": "Mayur Vihar, Delhi",
                "credit_limit": Decimal("110000.00"),
                "outstanding_balance": Decimal("40000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-013",
                "name": "Chawla Electric Works",
                "alias_names": "chawla, chawla electricals",
                "phone": "+91 98113 33445",
                "gstin": "07AAACC3429P1Z4",
                "city": "Tilak Nagar, Delhi",
                "credit_limit": Decimal("140000.00"),
                "outstanding_balance": Decimal("25000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-014",
                "name": "National Lighting Company",
                "alias_names": "national lights, national company",
                "phone": "+91 98114 44556",
                "gstin": "07AAACN4429Q1Z5",
                "city": "Kashmere Gate, Delhi",
                "credit_limit": Decimal("300000.00"),
                "outstanding_balance": Decimal("75000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-015",
                "name": "Pooja Light House",
                "alias_names": "pooja lights, pooja electricals",
                "phone": "+91 98115 55667",
                "gstin": "09AAACP5429R1Z6",
                "city": "Ghaziabad, UP",
                "credit_limit": Decimal("95000.00"),
                "outstanding_balance": Decimal("65000.00"),
                "tier": "C",
                "payment_terms": "7_days"
            },
            {
                "code": "CUST-016",
                "name": "Vikas Electric Store",
                "alias_names": "vikas store, vikas lights",
                "phone": "+91 98116 66778",
                "gstin": "06AAACV6429S1Z7",
                "city": "Faridabad, Haryana",
                "credit_limit": Decimal("130000.00"),
                "outstanding_balance": Decimal("22000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-017",
                "name": "Jai Hind Electricals",
                "alias_names": "jai hind, jai hind lights",
                "phone": "+91 98117 77889",
                "gstin": "07AAACJ7429T1Z8",
                "city": "Sadar Bazar, Delhi",
                "credit_limit": Decimal("160000.00"),
                "outstanding_balance": Decimal("50000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-018",
                "name": "Kohli Light & Sound",
                "alias_names": "kohli, kohli lights",
                "phone": "+91 98118 88990",
                "gstin": "07AAACK8429U1Z9",
                "city": "Rajouri Garden, Delhi",
                "credit_limit": Decimal("220000.00"),
                "outstanding_balance": Decimal("35000.00"),
                "tier": "A",
                "payment_terms": "30_days"
            },
            {
                "code": "CUST-019",
                "name": "Super Electrical Traders",
                "alias_names": "super electrical, super traders",
                "phone": "+91 98119 99001",
                "gstin": "07AAACS9429V1Z0",
                "city": "Model Town, Delhi",
                "credit_limit": Decimal("175000.00"),
                "outstanding_balance": Decimal("40000.00"),
                "tier": "B",
                "payment_terms": "15_days"
            },
            {
                "code": "CUST-020",
                "name": "Surya Electric World",
                "alias_names": "surya world, surya electric",
                "phone": "+91 98120 00112",
                "gstin": "07AAACS0429W1Z1",
                "city": "Dwarka, Delhi",
                "credit_limit": Decimal("150000.00"),
                "outstanding_balance": Decimal("12000.00"),
                "tier": "A",
                "payment_terms": "15_days"
            }
        ]
        for c in customers_data:
            cust = db.query(Customer).filter(Customer.distributor_id == dist.id, Customer.code == c["code"]).first()
            if not cust:
                db.add(Customer(distributor_id=dist.id, **c))

        db.flush()

        # 4. Seed 100 Lighting SKUs across 8 Major Wholesale Brands
        brands = ["Philips", "Havells", "Syska", "Crompton", "Wipro", "Orient", "Polycab", "Halonix"]
        categories = ["Panel Light", "Batten Light", "COB Downlight", "Flood Light", "Street Light", "Strip Light"]

        products_list = []

        # Specifically required key SKUs:
        # Philips 18W Cool White Panel & Warm White Panel
        products_list.append({
            "sku": "PHIL-18W-CW-PNL",
            "brand": "Philips",
            "category": "Panel Light",
            "model_name": "UltraSlim Square LED Panel 18W",
            "wattage": 18,
            "color_cct": "Cool White",
            "pack_size": 20,
            "unit": "PCS",
            "base_price": Decimal("240.00"),
            "gst_rate": Decimal("18.00"),
            "reorder_level": 50,
            "aliases": "philips 18 watt panel cool white, 18w panel cw, philips square panel"
        })
        products_list.append({
            "sku": "PHIL-18W-WW-PNL",
            "brand": "Philips",
            "category": "Panel Light",
            "model_name": "UltraSlim Square LED Panel 18W",
            "wattage": 18,
            "color_cct": "Warm White",
            "pack_size": 20,
            "unit": "PCS",
            "base_price": Decimal("240.00"),
            "gst_rate": Decimal("18.00"),
            "reorder_level": 50,
            "aliases": "philips 18 watt panel warm white, 18w panel ww, philips peela panel"
        })
        # Limited stock test SKU (40 requested, 25 available in Bawana, 60 in Bhagirath)
        products_list.append({
            "sku": "HAVL-36W-CW-BAT",
            "brand": "Havells",
            "category": "Batten Light",
            "model_name": "Platina 4ft LED Batten 36W",
            "wattage": 36,
            "color_cct": "Cool White",
            "pack_size": 25,
            "unit": "PCS",
            "base_price": Decimal("290.00"),
            "gst_rate": Decimal("18.00"),
            "reorder_level": 30,
            "aliases": "havells 36w batten, 36 watt patti, platina batten"
        })

        # Generate systematically to reach 100 high quality SKUs
        wattages_map = {
            "Panel Light": [7, 12, 15, 18, 24],
            "Batten Light": [10, 20, 22, 28, 36],
            "COB Downlight": [3, 7, 12, 18, 24],
            "Flood Light": [30, 50, 100, 150, 200],
            "Street Light": [24, 36, 45, 60, 90],
            "Strip Light": [25, 50]  # Wattage per 5m roll
        }

        sku_counter = 4
        for brand in brands:
            brand_code = brand[:4].upper()
            for cat in categories:
                w_list = wattages_map[cat]
                for w in w_list:
                    if len(products_list) >= 100:
                        break
                    for cct in ["Cool White", "Warm White", "Natural White"]:
                        if len(products_list) >= 100:
                            break
                        cct_code = "CW" if cct == "Cool White" else ("WW" if cct == "Warm White" else "NW")
                        cat_code = cat.split()[0][:3].upper()
                        sku_code = f"{brand_code}-{w}W-{cct_code}-{cat_code}-{sku_counter:02d}"

                        # Base price logic based on category and wattage
                        if cat == "Panel Light":
                            price = Decimal(str(120 + w * 7))
                            pack = 20
                        elif cat == "Batten Light":
                            price = Decimal(str(100 + w * 5))
                            pack = 25
                        elif cat == "COB Downlight":
                            price = Decimal(str(150 + w * 12))
                            pack = 30
                        elif cat == "Flood Light":
                            price = Decimal(str(350 + w * 6))
                            pack = 10
                        elif cat == "Street Light":
                            price = Decimal(str(450 + w * 8))
                            pack = 8
                        else:  # Strip Light
                            price = Decimal(str(280 + w * 4))
                            pack = 15

                        products_list.append({
                            "sku": sku_code,
                            "brand": brand,
                            "category": cat,
                            "model_name": f"{brand} Professional {cat} {w}W",
                            "wattage": w,
                            "color_cct": cct,
                            "pack_size": pack,
                            "unit": "PCS",
                            "base_price": price,
                            "gst_rate": Decimal("18.00"),
                            "reorder_level": 40,
                            "aliases": f"{brand.lower()} {w} watt {cat.lower()}, {w}w {cct_code.lower()}"
                        })
                        sku_counter += 1

        print(f"Adding {len(products_list)} product SKUs...")
        for p in products_list:
            prod = db.query(Product).filter(Product.distributor_id == dist.id, Product.sku == p["sku"]).first()
            if not prod:
                db.add(Product(distributor_id=dist.id, **p))

        db.flush()

        # 5. Seed Inventory across 3 Godowns for all Products
        all_prods = db.query(Product).filter(Product.distributor_id == dist.id).all()
        bawana_wh = wh_objs["BAWANA"]
        bhagirath_wh = wh_objs["BHAGIRATH"]
        noida_wh = wh_objs["NOIDA"]

        for prod in all_prods:
            # Special case for Philips 18W CW Panel
            if prod.sku == "PHIL-18W-CW-PNL":
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bawana_wh.id, product_id=prod.id, on_hand=300, reserved=20, damaged=5, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bhagirath_wh.id, product_id=prod.id, on_hand=150, reserved=10, damaged=0, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=noida_wh.id, product_id=prod.id, on_hand=200, reserved=0, damaged=0, blocked=0))
            elif prod.sku == "PHIL-18W-WW-PNL":
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bawana_wh.id, product_id=prod.id, on_hand=200, reserved=15, damaged=5, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bhagirath_wh.id, product_id=prod.id, on_hand=100, reserved=10, damaged=0, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=noida_wh.id, product_id=prod.id, on_hand=120, reserved=0, damaged=0, blocked=0))
            elif prod.sku == "HAVL-36W-CW-BAT":
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bawana_wh.id, product_id=prod.id, on_hand=30, reserved=5, damaged=0, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bhagirath_wh.id, product_id=prod.id, on_hand=70, reserved=10, damaged=0, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=noida_wh.id, product_id=prod.id, on_hand=50, reserved=0, damaged=0, blocked=0))
            else:
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bawana_wh.id, product_id=prod.id, on_hand=150, reserved=10, damaged=2, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=bhagirath_wh.id, product_id=prod.id, on_hand=80, reserved=5, damaged=1, blocked=0))
                db.add(Inventory(distributor_id=dist.id, warehouse_id=noida_wh.id, product_id=prod.id, on_hand=100, reserved=0, damaged=0, blocked=0))

        # 6. Seed a few existing Sales Orders and Tally entries for realistic dashboard KPIs
        sharma_cust = db.query(Customer).filter(Customer.distributor_id == dist.id, Customer.code == "CUST-001").first()
        op_user = db.query(User).filter(User.distributor_id == dist.id, User.username == "operator").first()

        sample_order = Order(
            distributor_id=dist.id,
            order_number="SO-2026-00001",
            customer_id=sharma_cust.id,
            warehouse_id=bawana_wh.id,
            status="CONFIRMED",
            order_type="SALES_ORDER",
            subtotal=Decimal("12000.00"),
            gst_amount=Decimal("2160.00"),
            total_amount=Decimal("14160.00"),
            created_by_id=op_user.id,
            voice_transcript="Sharma Traders ke liye 50 Philips 18 watt cool white panels ka order banao",
            approval_required=False,
            version=1
        )
        db.add(sample_order)
        db.flush()

        phil_cw = db.query(Product).filter(Product.distributor_id == dist.id, Product.sku == "PHIL-18W-CW-PNL").first()
        db.add(OrderItem(
            order_id=sample_order.id,
            product_id=phil_cw.id,
            quantity=50,
            pack_units="PCS",
            cartons=Decimal("2.50"),
            unit_price=Decimal("240.00"),
            total_price=Decimal("12000.00"),
            gst_amount=Decimal("2160.00"),
            notes="Demo seeded order"
        ))

        # Seed initial Tally queue item
        db.add(TallyQueue(
            distributor_id=dist.id,
            order_id=sample_order.id,
            status="SYNCED",
            attempts=1,
            tally_xml="<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><VOUCHER NUMBER='SO-2026-00001'/></BODY></ENVELOPE>"
        ))

        # Seed Audit Log
        db.add(AuditLog(
            distributor_id=dist.id,
            entity_type="SYSTEM",
            action="DATABASE_SEEDED",
            user_id=op_user.id,
            details="Seeded 100 SKUs, 20 customers, 3 warehouses, and initial inventory."
        ))

        db.commit()
        print("MandiFlow OS database successfully seeded!")
    except Exception as e:
        db.rollback()
        print(f"Error seeding database: {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
