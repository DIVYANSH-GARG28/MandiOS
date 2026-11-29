import re
from typing import Any, Dict, List, Optional, Tuple, Union

QuantityValue = Union[int, float]

# Indian / Hindi numbering mappings (including colloquial Delhi NCR / Western UP / Haryanvi phonetic forms)
HINDI_NUMBER_WORDS: Dict[str, QuantityValue] = {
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
    "ek hazaar": 1000, "do hazaar": 2000, "paanch hazaar": 5000,
    # Fractional Hindi quantities (e.g. dhai carton = 2.5 cartons, dedh carton = 1.5 cartons)
    "adha": 0.5, "aadha": 0.5, "half": 0.5,
    "sawa": 1.25,
    "dedh": 1.5, "dhedh": 1.5, "sadhe ek": 1.5,
    "paune do": 1.75,
    "sawa do": 2.25,
    "dhai": 2.5, "sadhe do": 2.5,
    "paune teen": 2.75,
    "sadhe teen": 3.5,
    "sadhe chaar": 4.5,
    "sadhe paanch": 5.5,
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
    "boxes": "CARTON",
}

KNOWN_BRANDS = ["Philips", "Havells", "Syska", "Crompton", "Wipro", "Orient", "Polycab", "Halonix"]
KNOWN_CATEGORIES = ["Panel Light", "Batten Light", "COB Downlight", "Flood Light", "Street Light", "Strip Light", "Chandelier"]

CATEGORY_ALIASES = {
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


DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

DEVANAGARI_WORD_MAP = {
    "शर्मा": "sharma",
    "ट्रेडर्स": "traders",
    "इलेक्ट्रिकल्स": "electricals",
    "गुप्ता": "gupta",
    "फिलिप्स": "philips",
    "पिलिप्स": "philips",
    "हैवेल्स": "havells",
    "हेवेल्स": "havells",
    "सिस्का": "syska",
    "सिसका": "syska",
    "क्रॉम्पटन": "crompton",
    "विप्रो": "wipro",
    "पैनल": "panel",
    "बैटन": "batten",
    "पट्टी": "patti",
    "लाइट": "light",
    "लाइट्स": "lights",
    "वॉट": "watt",
    "वाट": "watt",
    "पीस": "pieces",
    "पीसेज": "pieces",
    "कार्टन": "carton",
    "पेटी": "peti",
    "पचास": "pachaas",
    "सौ": "sau",
    "सवा": "sawa",
    "पौने": "paune",
    "साढ़े": "sadhe",
    "साढे": "sadhe",
    "हज़ार": "hazaar",
    "हजार": "hazaar",
    "ढाई": "dhai",
    "डेढ़": "dedh",
    "दो": "do",
    "बदल": "badal",
    "हटा": "hata",
    "भेज": "bhej",
    "दोबारा": "dobara",
    "बवाना": "bawana",
    "गोदाम": "godown",
    "कूल": "cool",
    "वॉर्म": "warm",
    "व्हाइट": "white",
    "सफेद": "safed",
    "पीला": "peela",
    "और": "aur",
    "नहीं": "nahi",
    "हटाओ": "hatao",
    "ऑर्डर": "order",
    "बनाओ": "banao",
    "कन्फर्म": "confirm",
    "करो": "karo",
    "के लिए": "ke liye",
    "से": "se",
}

PHONETIC_REPLACEMENTS = {
    "pilips": "philips",
    "philip": "philips",
    "fillips": "philips",
    "havels": "havells",
    "havel": "havells",
    "hevels": "havells",
    "siskaa": "syska",
    "siska": "syska",
    "krompton": "crompton",
    "wott": "watt",
    "vaat": "watt",
    "bavana": "bawana",
    "bhayana": "bawana",
    "bhagirat": "bhagirath",
    "pachas": "pachaas",
    "pichas": "pachaas",
    "hatado": "hata do",
    "nikaldo": "nikal do",
    "badaldo": "badal do",
    "bhejdo": "bhej do",
    "kardo": "kar do",
    "doosre": "dusre",
    "doosri": "dusri",
    "kartons": "carton",
    "karton": "carton",
    "kartan": "carton",
    "tannel": "panel",
    "vikro": "wipro",
    "chalice": "chalis",
    "sava": "sawa",
    "pachhatar": "75",
}


def normalize_text(text: str) -> str:
    """Clean and normalize transcript for Hindi Devanagari, Hinglish, and regional NCR accents."""
    t = text.translate(DEVANAGARI_DIGITS).lower().strip()
    for dev, lat in sorted(DEVANAGARI_WORD_MAP.items(), key=lambda kv: -len(kv[0])):
        if dev in t:
            t = t.replace(dev, f" {lat} ")
    # Separate attached digits before multi-letter words (e.g. "120Syska", "10Kartons") while preserving "18W", "SO-2026-00001", ordinals
    t = re.sub(r"\b(\d+)(?!(?:st|nd|rd|th)\b)([a-z]{3,})\b", r"\1 \2", t)
    # Preserve decimal points in numbers like 2.5; strip punctuation elsewhere
    t = re.sub(r"(?<!\d)\.(?!\d)|(?<=\d)\.(?!\d)|(?<!\d)\.(?=\d)", " ", t)
    t = re.sub(r"[!?।]", " ", t)
    t = re.sub(r",", " ", t)
    for src, dst in PHONETIC_REPLACEMENTS.items():
        t = re.sub(r"\b" + re.escape(src) + r"\b", dst, t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def extract_order_number(text: str) -> Optional[str]:
    """Extract order number like SO-2026-00001 from transcript."""
    m = re.search(r"\bSO-\d{4}-\d{3,6}\b", text.upper())
    return m.group(0) if m else None


def _has_product_cue(norm_fragment: str) -> bool:
    if extract_brand(norm_fragment) or extract_category(norm_fragment) or extract_wattage(norm_fragment):
        return True
    if any(k in norm_fragment for k in ["light", "lights", "bulb", "lamp", "sku"]):
        return True
    return False


def _is_non_item_action_clause(norm_fragment: str) -> bool:
    action_only_markers = [
        "credit check", "stock dekho", "godown mein stock", "order banao", "ka order",
        "ke liye", "bawana godown", "bhagirath", "noida",
    ]
    if _has_product_cue(norm_fragment):
        return False
    qty, _, _ = parse_quantity_and_unit(norm_fragment)
    if qty is not None:
        return False
    return any(m in norm_fragment for m in action_only_markers) or len(norm_fragment.split()) <= 3


def _strip_imperative_do(norm_fragment: str) -> str:
    """Remove Hindi imperative auxiliary 'do' (give/do) without removing numeric 'do' (2)."""
    s = re.sub(
        r"\b(kar|hata|nikal|badal|bhej|rehne|check|dikha|bata|laga|rakh|jod|dijiye|cancel|add|remove|change|replace)\s+do\b",
        r"\1",
        norm_fragment,
    )
    # Remove standalone trailing 'do' only if not part of compound numbers ("paune do", "sawa do", "sadhe do")
    s = re.sub(r"(?<!paune )(?<!sawa )(?<!sadhe )\bdo$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def split_order_clauses(text: str) -> List[str]:
    """
    Split multi-item transcripts separated by newlines, commas, or Hinglish connectors
    ('aur', 'plus', 'tatha', 'saath mein', '&') while preserving corrections ('50 nahi, 15')
    and filtering out trailing non-item action clauses ('aur Bawana godown mein stock dekho').
    """
    # Keep "X nahi, Y" intact before comma splitting
    raw_lines = [ln.strip() for ln in re.split(r"[\r\n;]+", text.strip()) if ln.strip()]
    if not raw_lines:
        return []

    candidate_chunks: List[str] = []
    for ln in raw_lines:
        # Mask "nahi," so corrections stay together
        protected = re.sub(r"\bnahi\s*,", " nahi ", ln, flags=re.IGNORECASE)
        comma_parts = [p.strip() for p in re.split(r",", protected) if p.strip()]
        for part in comma_parts:
            # Do not split additive phrases like "5 aur add karo" or "10 piece aur do"
            aur_parts = re.split(
                r"\s+(?:aur(?!\s+(?:add|bhi|jod|karo|kar\s+do|chahiye|banao|de|do|bhej)\b)|plus|tatha|saath\s+mein|&)\s+",
                part,
                flags=re.IGNORECASE,
            )
            if len(aur_parts) > 1:
                merged: List[str] = []
                for sub in aur_parts:
                    sub_clean = sub.strip()
                    if not sub_clean:
                        continue
                    norm_sub = normalize_text(sub_clean)
                    if _is_non_item_action_clause(norm_sub):
                        continue
                    merged.append(sub_clean)
                candidate_chunks.extend(merged if merged else [part])
            else:
                candidate_chunks.append(part)

    item_clauses = [c for c in candidate_chunks if _has_product_cue(normalize_text(c))]
    return item_clauses if item_clauses else [text.strip()]


def extract_item_target_hints(text: str) -> Dict[str, Any]:
    """Identify which existing line item a correction, removal, or replacement targets."""
    norm = normalize_text(text)
    index_hint: Optional[int] = None

    if re.search(r"\b(?:first|1st|pehla|pehli|line\s*1|item\s*1)\b", norm):
        index_hint = 0
    elif re.search(r"\b(?:second|2nd|doosra|dusra|dusri|line\s*2|item\s*2)\b", norm):
        index_hint = 1
    elif re.search(r"\b(?:third|3rd|teesra|tisra|line\s*3|item\s*3)\b", norm):
        index_hint = 2
    elif re.search(r"\b(?:last|aakhiri|akhiri)\b", norm):
        index_hint = -1

    target_qty: Optional[QuantityValue] = None
    target_unit: Optional[str] = None
    wala_match = re.search(
        r"\b([a-z0-9.]+(?:\s+[a-z]+)?)\s+(piece|pieces|pcs|nag|peece|pc|carton|cartons|peti|dabba|box|boxes)\s*(?:wala|wali|wale)\b",
        norm,
    )
    if wala_match:
        qty_token = wala_match.group(1).strip()
        unit_token = wala_match.group(2).strip()
        target_unit = UNIT_KEYWORDS.get(unit_token, "PCS")
        try:
            target_qty = _coerce_qty(float(qty_token))
        except ValueError:
            if qty_token in HINDI_NUMBER_WORDS:
                target_qty = _coerce_qty(HINDI_NUMBER_WORDS[qty_token])
            else:
                # Try last word of multi-word prefix (e.g. "ke do carton wala" -> "do")
                last_tok = qty_token.split()[-1]
                if last_tok in HINDI_NUMBER_WORDS:
                    target_qty = _coerce_qty(HINDI_NUMBER_WORDS[last_tok])

    return {
        "index_hint": index_hint,
        "brand": extract_brand(norm),
        "category": extract_category(norm),
        "wattage": extract_wattage(norm),
        "color": extract_color_cct(norm),
        "target_qty": target_qty,
        "target_unit": target_unit,
    }


def extract_intent(text: str) -> str:
    """Determine operational intent from user speech."""
    norm = normalize_text(text)

    if any(k in norm for k in ["order cancel", "cancel order", "cancel karo", "cancel kar do", "rehne do", "poora cancel", "pura cancel"]):
        return "CANCEL"

    if any(k in norm for k in ["hatao", "hata do", "remove", "nikalo", "nikal do", "delete", "uda do"]):
        hints = extract_item_target_hints(norm)
        if (
            hints["index_hint"] is not None
            or hints["brand"]
            or hints["category"]
            or hints["target_qty"] is not None
            or any(tok in norm for tok in ["item", "line", "wala", "wali", "wale"])
        ):
            return "REMOVE_ITEM"
        return "CANCEL"

    if any(k in norm for k in ["ki jagah", "ke jagah", "instead of", "replace", "badal do", "badlo", "item badal", "item change", "change item"]):
        return "REPLACE_ITEM"

    if any(k in norm for k in ["stock kitna", "kitna maal", "available hai kya", "stock check", "batao kitna stock", "maal pada hai"]):
        return "STOCK_ENQUIRY"

    if any(k in norm for k in ["udhaar", "balance check", "credit limit", "hisaab batao", "kitna baaki", "outstanding kitna"]):
        return "BALANCE_ENQUIRY"

    if any(k in norm for k in ["total batao", "total kitna", "bill batao", "bill kitna", "order summary", "summary batao", "draft batao", "kitna hua", "kya total"]):
        return "ORDER_SUMMARY"

    if extract_order_number(text) or any(k in norm for k in ["order status", "sync hua", "kaha tak pahucha", "order number", "order ka status", "status batao"]):
        return "STATUS_CHECK"

    if any(k in norm for k in ["confirm", "haan confirm karo", "confirm order", "ha confirm", "theek hai confirm"]):
        return "CONFIRM_INTENT"

    if any(k in norm for k in [
        "dusre godown", "dusra godown", "other godown", "other warehouse",
        "dusre warehouse", "dusra warehouse", "alternate warehouse", "alternate godown",
        "godown change", "warehouse change", "dusri jagah se",
    ]):
        return "SWITCH_WAREHOUSE"

    if extract_warehouse_candidate(norm) and not _has_product_cue(norm) and "order" not in norm:
        qty_chk, _, _ = parse_quantity_and_unit(norm)
        if qty_chk is None:
            return "SWITCH_WAREHOUSE"

    if any(k in norm for k in ["bhi add", "add karo", "add kar do", "ek aur", "aur add", "jodo", "add more", "aur jodo"]) or norm.startswith("add "):
        return "ADD_ITEM"

    if re.search(
        r"\b(\d+(?:\.\d+)?|[a-z]+)\s+nahi\b|\bchange\s+karo\b|\bgalat\s+ho\s+gaya\b|\bwrong\s+quantity\b|(?:\d+(?:\.\d+)?|pieces?|pcs|cartons?|peti)\s+kar\s+do\b",
        norm,
    ):
        return "CORRECTION"

    return "CREATE_ORDER"


def _detect_unit(norm: str, explicit_unit: Optional[str] = None) -> str:
    if explicit_unit and explicit_unit in UNIT_KEYWORDS:
        return UNIT_KEYWORDS[explicit_unit]
    if any(re.search(r"\b" + u + r"\b", norm) for u in ["carton", "cartons", "peti", "dabba", "box", "boxes"]):
        return "CARTON"
    return "PCS"


def _coerce_qty(val: Union[int, float]) -> QuantityValue:
    fval = float(val)
    return int(fval) if fval.is_integer() else fval


def parse_quantity_and_unit(text: str) -> Tuple[Optional[QuantityValue], str, Optional[QuantityValue]]:
    """
    Extracts quantity (int or float for fractions like 'dhai' / '2.5'), unit (PCS vs CARTON),
    and handles Indian number words.
    Ignores technical numbers like '18 watt', '36w', '6500k', 'sector 63', 'SO-2026-00001'.
    """
    norm = normalize_text(text)

    # 1. Check correction pattern first: "50 nahi, 15 pieces" or "pachaas nahi, pandrah pieces"
    correction_match = re.search(r"(\d+(?:\.\d+)?|[a-z]+)\s+nahi\s+(.+)$", norm)
    if correction_match:
        target_part = _strip_imperative_do(correction_match.group(2).strip())
        num_m = re.search(r"\b(\d+(?:\.\d+)?)\b", target_part)
        if num_m:
            qty = _coerce_qty(float(num_m.group(1)))
            return qty, _detect_unit(target_part if _detect_unit(target_part) == "CARTON" else norm), qty
        for w, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
            if re.search(r"\b" + re.escape(w) + r"\b", target_part):
                qval = _coerce_qty(val)
                return qval, _detect_unit(norm), qval

    # Strip technical specifications (wattages, CCT Kelvin, order numbers, sectors, item/line numbers) before quantity matching
    cleaned = re.sub(r"\bso-\d{4}-\d+\b", " ", norm)
    cleaned = re.sub(r"\b\d+\s*(?:watt|watts|w|wat|vat|k|mm|ft|feet|inch|mtr|meter)\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:sector|sec|line|item)\s*\d+\b", " ", cleaned)
    cleaned = _strip_imperative_do(cleaned)

    # 2. Check compound Hindi number phrases (e.g. "dedh sau", "dhai sau", "sadhe teen")
    for phrase, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
        if " " not in phrase:
            continue
        if re.search(r"\b" + re.escape(phrase) + r"\b", cleaned):
            qval = _coerce_qty(val)
            return qval, _detect_unit(cleaned), qval

    # 3. Check numeric digits (integers or decimals like 2.5 carton, 50 pieces)
    digit_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(piece|pieces|pcs|nag|peece|pc|carton|cartons|peti|dabba|box|boxes)?\b", cleaned)
    if digit_match:
        qty = _coerce_qty(float(digit_match.group(1)))
        unit = _detect_unit(cleaned, digit_match.group(2))
        return qty, unit, qty

    # 4. Check single Hindi number words (including 'dhai', 'dedh', 'sawa', 'bees', 'pachaas')
    for word, val in sorted(HINDI_NUMBER_WORDS.items(), key=lambda x: -len(x[0])):
        if " " in word:
            continue
        if re.search(r"\b" + re.escape(word) + r"\b", cleaned):
            qval = _coerce_qty(val)
            return qval, _detect_unit(cleaned), qval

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
    for kw, cat in CATEGORY_ALIASES.items():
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
