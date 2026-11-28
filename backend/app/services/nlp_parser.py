import re
from typing import Optional, Tuple

# Indian / Hindi numbering mappings (including colloquial Delhi NCR / Western UP / Haryanvi phonetic forms)
HINDI_NUMBER_WORDS = {
    "ek": 1, "ik": 1, "one": 1,
    "do": 2, "two": 2,
    "teen": 3, "tin": 3, "three": 3,
    "chaar": 4, "char": 4, "four": 4,
    "paanch": 5, "panch": 5, "five": 5,
    "chhah": 6, "che": 6, "chhe": 6, "six": 6,
    "saat": 7, "sat": 7, "seven": 7,
    "aath": 8, "ath": 8, "eight": 8,
    "nau": 9, "no": 9, "nine": 9,
    "das": 10, "dus": 10, "ten": 10,
    "gyaarah": 11, "gyara": 11, "eleven": 11,
    "baarah": 12, "bara": 12, "twelve": 12,
    "terah": 13, "tera": 13, "thirteen": 13,
    "chaudah": 14, "chouda": 14, "fourteen": 14,
    "pandrah": 15, "pandra": 15, "fifteen": 15,
    "solah": 16, "sola": 16, "sixteen": 16,
    "satrah": 17, "satra": 17, "seventeen": 17,
    "athaarah": 18, "athara": 18, "eighteen": 18,
    "unnis": 19, "unnees": 19, "nineteen": 19,
    "bees": 20, "twenty": 20,
    "pachees": 25, "pachis": 25, "twenty five": 25,
    "tees": 30, "thirty": 30,
    "paitees": 35, "thirty five": 35,
    "chaalees": 40, "chalis": 40, "forty": 40,
    "paintaalees": 45, "forty five": 45,
    "pachaas": 50, "pachas": 50, "fifty": 50,
    "saath": 60, "sath": 60, "sixty": 60,
    "sattar": 70, "seventy": 70,
    "assi": 80, "eighty": 80,
    "nabbe": 90, "ninety": 90,
    "sau": 100, "so": 100, "hundred": 100,
    "sawa sau": 125,
    "dedh sau": 150, "dhedh sau": 150, "dedhso": 150, "one fifty": 150,
    "paune do sau": 175,
    "do sau": 200, "two hundred": 200,
    "sawa do sau": 225,
    "dhai sau": 250, "dhaiso": 250, "two fifty": 250,
    "paune teen sau": 275,
    "teen sau": 300,
    "chaar sau": 400,
    "paanch sau": 500, "panch sau": 500, "five hundred": 500,
    "hazaar": 1000, "hazar": 1000, "thousand": 1000,
    "ek hazaar": 1000, "do hazaar": 2000, "paanch hazaar": 5000
}

UNIT_KEYWORDS = {
    "piece": "PCS",
    "pieces": "PCS",
    "pcs": "PCS",
    "nag": "PCS",
    "peece": "PCS",
    "pc": "PCS",
    "carton": "CARTON",
    "cartons": "CARTON",
    "peti": "CARTON",
    "dabba": "CARTON",
    "box": "CARTON",
    "boxes": "CARTON"
}

KNOWN_BRANDS = ["Philips", "Havells", "Syska", "Crompton", "Wipro", "Orient", "Polycab", "Halonix"]
KNOWN_CATEGORIES = ["Panel Light", "Batten Light", "COB Downlight", "Flood Light", "Street Light", "Strip Light", "Chandelier"]


def normalize_text(text: str) -> str:
    """Clean and normalize transcript for Indian speech / accents."""
    t = text.lower().strip()
    t = re.sub(r"[,\.!?]", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t


def extract_order_number(text: str) -> Optional[str]:
    """Extract order number like SO-2026-00001 from transcript."""
    m = re.search(r"\bSO-\d{4}-\d{3,6}\b", text.upper())
    return m.group(0) if m else None


def extract_intent(text: str) -> str:
    """Determine operational intent from user speech."""
    norm = normalize_text(text)

    if any(k in norm for k in ["cancel", "cancel karo", "hatao", "rehne do", "order cancel"]):
        return "CANCEL"

    if re.search(r"\b(\d+|[a-z]+)\s+nahi\b|\bchange\s+karo\b|\bgalat\s+ho\s+gaya\b|\bwrong\s+quantity\b", norm):
        return "CORRECTION"

    if any(k in norm for k in ["confirm", "haan confirm karo", "confirm order", "ha confirm", "theek hai confirm"]):
        return "CONFIRM_INTENT"

    if any(k in norm for k in ["stock kitna", "kitna maal", "available hai kya", "stock check", "batao kitna stock", "maal pada hai"]):
        return "STOCK_ENQUIRY"

    if any(k in norm for k in ["udhaar", "balance check", "credit limit", "hisaab batao", "kitna baaki", "outstanding kitna"]):
        return "BALANCE_ENQUIRY"

    if extract_order_number(text) or any(k in norm for k in ["order status", "sync hua", "kaha tak pahucha", "order number", "order ka status", "status batao"]):
        return "STATUS_CHECK"

    return "CREATE_ORDER"


def _detect_unit(norm: str, explicit_unit: Optional[str] = None) -> str:
    if explicit_unit and explicit_unit in UNIT_KEYWORDS:
        return UNIT_KEYWORDS[explicit_unit]
    if any(re.search(r"\b" + u + r"\b", norm) for u in ["carton", "cartons", "peti", "dabba", "box", "boxes"]):
        return "CARTON"
    return "PCS"


def parse_quantity_and_unit(text: str) -> Tuple[Optional[int], str, Optional[int]]:
    """
    Extracts quantity, unit (PCS vs CARTON), and handles Indian number words.
    Ignores technical numbers like '18 watt', '36w', '6500k', 'sector 63', 'SO-2026-00001'.
    Returns: (parsed_quantity, unit_type, raw_numeric_value)
    """
    norm = normalize_text(text)

    # 1. Check correction pattern first: "50 nahi, 15 pieces" or "pachaas nahi, pandrah pieces"
    correction_match = re.search(r"(\d+|[a-z]+)\s+nahi\s+(.+)$", norm)
    if correction_match:
        target_part = correction_match.group(2).strip()
        num_m = re.search(r"\b(\d+)\b", target_part)
        if num_m:
            qty = int(num_m.group(1))
            return qty, _detect_unit(norm), qty
        for w, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
            if re.search(r"\b" + re.escape(w) + r"\b", target_part):
                return val, _detect_unit(norm), val

    # Strip technical specifications (wattages, CCT Kelvin, order numbers, sectors) before quantity matching
    cleaned = re.sub(r"\bso-\d{4}-\d+\b", " ", norm)
    cleaned = re.sub(r"\b\d+\s*(?:watt|watts|w|wat|vat|k|mm|ft|feet|inch|mtr|meter)\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:sector|sec)\s*\d+\b", " ", cleaned)

    # 2. Check compound Hindi number phrases (e.g. "dedh sau", "dhai sau", "paune do sau")
    for phrase, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
        if " " not in phrase:
            continue
        if re.search(r"\b" + re.escape(phrase) + r"\b", cleaned):
            return val, _detect_unit(cleaned), val

    # 3. Check standard numeric digits (e.g., 50 pieces, 2 cartons, 100 nag, or standalone 50)
    digit_match = re.search(r"\b(\d+)\s*(piece|pieces|pcs|nag|peece|pc|carton|cartons|peti|dabba|box|boxes)?\b", cleaned)
    if digit_match:
        qty = int(digit_match.group(1))
        unit = _detect_unit(cleaned, digit_match.group(2))
        return qty, unit, qty

    # 4. Check single Hindi number words (e.g. "bees", "pachaas", "do carton")
    for word, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
        if " " in word:
            continue
        if re.search(r"\b" + re.escape(word) + r"\b", cleaned):
            return val, _detect_unit(cleaned), val

    return None, "PCS", None


def extract_wattage(text: str) -> Optional[int]:
    """Extracts wattage like '18 watt', '18w', '18 watts', '18 wat'."""
    norm = normalize_text(text)
    m = re.search(r"\b(\d+)\s*(?:watt|watts|w|wat|vat)\b", norm)
    return int(m.group(1)) if m else None


def extract_color_cct(text: str) -> Optional[str]:
    """Extracts CCT / color preference in English and Hindi."""
    norm = normalize_text(text)
    if any(k in norm for k in ["warm white", "ww", "peela", "yellow", "3000k"]):
        return "Warm White"
    if any(k in norm for k in ["natural white", "nw", "neutral white", "4000k"]):
        return "Natural White"
    if any(k in norm for k in ["cool white", "cw", "safed", "6500k", "cool"]):
        return "Cool White"
    if any(k in norm for k in ["rgb", "multi color", "rangin"]):
        return "RGB"
    if re.search(r"\bwhite\b", norm):
        return "Cool White"
    return None


def extract_brand(text: str) -> Optional[str]:
    norm = normalize_text(text)
    for b in KNOWN_BRANDS:
        if re.search(r"\b" + re.escape(b.lower()) + r"\b", norm):
            return b
    return None


def extract_category(text: str) -> Optional[str]:
    norm = normalize_text(text)
    category_aliases = {
        "panel": "Panel",
        "batten": "Batten",
        "patti": "Batten",
        "tubelight": "Batten",
        "cob": "COB",
        "downlight": "COB",
        "flood": "Flood",
        "street": "Street",
        "strip": "Strip",
        "chandelier": "Chandelier",
    }
    for kw, cat in category_aliases.items():
        if re.search(r"\b" + kw + r"s?\b", norm):
            return cat
    return None


def extract_warehouse_candidate(text: str) -> Optional[str]:
    """Extract warehouse mention (Bawana, Bhagirath Palace, Noida)."""
    norm = normalize_text(text)
    if any(k in norm for k in ["bawana", "bavana", "bawana se", "bawana godown"]):
        return "BAWANA"
    if any(k in norm for k in ["bhagirath", "bhagirath palace", "chandni chowk", "delhi hub", "main hub"]):
        return "BHAGIRATH"
    if any(k in norm for k in ["noida", "noida sec 63", "noida godown", "noida depot"]):
        return "NOIDA"
    return None
