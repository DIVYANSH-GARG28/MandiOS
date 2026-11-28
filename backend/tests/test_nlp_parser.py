import pytest
from app.services.nlp_parser import (
    normalize_text, extract_intent, parse_quantity_and_unit,
    extract_wattage, extract_color_cct, extract_warehouse_candidate
)

def test_indian_numbers():
    assert parse_quantity_and_unit("pachaas piece")[0] == 50
    assert parse_quantity_and_unit("dedh sau pieces")[0] == 150
    assert parse_quantity_and_unit("dhai sau nag")[0] == 250
    assert parse_quantity_and_unit("paune do sau piece")[0] == 175
    assert parse_quantity_and_unit("ek hazaar pieces")[0] == 1000

def test_carton_detection():
    qty, unit, raw = parse_quantity_and_unit("do carton")
    assert qty == 2
    assert unit == "CARTON"

    qty, unit, raw = parse_quantity_and_unit("paanch peti")
    assert qty == 5
    assert unit == "CARTON"

def test_quantity_correction():
    # "50 nahi, 15 pieces"
    qty, unit, raw = parse_quantity_and_unit("50 nahi, 15 pieces")
    assert qty == 15
    assert unit == "PCS"

    qty, unit, raw = parse_quantity_and_unit("100 nahi, 20 piece")
    assert qty == 20

def test_extract_wattage_and_color():
    assert extract_wattage("18 watt cool white panel") == 18
    assert extract_wattage("havells 36w batten") == 36
    assert extract_wattage("50 watts flood light") == 50

    assert extract_color_cct("cool white panel") == "Cool White"
    assert extract_color_cct("warm white cob") == "Warm White"
    assert extract_color_cct("safed batti") == "Cool White"
    assert extract_color_cct("peela light") == "Warm White"

def test_extract_warehouses():
    assert extract_warehouse_candidate("Bawana godown se") == "BAWANA"
    assert extract_warehouse_candidate("Bhagirath Palace hub") == "BHAGIRATH"
    assert extract_warehouse_candidate("Noida depot") == "NOIDA"

def test_intents():
    assert extract_intent("Sharma Traders ke liye 50 Philips panel ka order banao") == "CREATE_ORDER"
    assert extract_intent("Philips 18W ka stock kitna hai Bawana mein") == "STOCK_ENQUIRY"
    assert extract_intent("Sharma Electricals ka udhaar kitna hai") == "BALANCE_ENQUIRY"
    assert extract_intent("Haan, confirm karo") == "CONFIRM_INTENT"
    assert extract_intent("Order cancel karo") == "CANCEL"
