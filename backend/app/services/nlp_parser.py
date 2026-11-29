import re
import unicodedata
from collections.abc import Iterable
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

# Canonical Hindi cardinals, including compounds that should survive normalization.
_HINDI_CARDINALS = (
    "शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस "
    "बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस "
    "छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास "
    "पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ "
    "छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी "
    "इक्यासी बयासी तिरासी चौरासी पचासी छियासी सतासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पंचानवे "
    "छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()
_HINDI_NUMERALS = {unicodedata.normalize("NFC", word): str(i) for i, word in enumerate(_HINDI_CARDINALS) if i != 2}
_HINDI_NUMERALS.update({
    "पांच": "5", "पन्द्रह": "15", "सताईस": "27", "उनतीस": "29", "इकत्तीस": "31", "पैन्तीस": "35",
    "अठ्ठाईस": "28", "छियालीस": "46", "पचहत्तर": "75", "पचानवे": "95", "पचान्वे": "95", "निन्यानवे": "99",
    "सवा सौ": "125", "डेढ़ सौ": "150", "ढाई सौ": "250",
})
HINDI_NUMBER_WORDS.update({
    "unnis": 19, "unis": 19, "ikkees": 21, "ikkis": 21, "chaubees": 24, "sattais": 27,
    "untees": 29, "iktees": 31, "ikattis": 31, "battees": 32, "adtees": 38, "chaalis": 40,
    "iktaalis": 41, "taintaalis": 43, "chhiyaalis": 46, "chiyalis": 46, "saintaalis": 47,
    "adtaalis": 48, "tirpan": 53, "chhappan": 56, "iksath": 61, "baasath": 62,
    "sadsath": 67, "bahattar": 72, "tihattar": 73, "bayaasi": 82, "chauranve": 94,
    "dedh so": 150, "dhai so": 250,
})
_ENGLISH_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_ENGLISH_ONES = "one two three four five six seven eight nine".split()
HINDI_NUMBER_WORDS.update({
    f"{tens} {ones}": 10 * tens_value + ones_value
    for tens_value, tens in enumerate(_ENGLISH_TENS, 2)
    for ones_value, ones in enumerate(_ENGLISH_ONES, 1)
})
_TECHNICAL_NUMBER = re.compile(
    r"\b(?:\d+(?:\.\d+)?|[a-z]+)\s*(?:wattages?|watts?|w|wat|vat|vaat|vaatkul|vatkul|vaath|vath|waat|wad|ward|k|mm|ft|feet|inch|mtr|meter)\b"
)
_REPLACEMENT_SEPARATOR = re.compile(r"\b(?:ki jagah|ke jagah|hata ke|hata kar|with)\b")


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
    "गुप्ता लाइट हाउस": "gupta light house",
    "लाइट हाउस": "light house",
    "रमेश": "ramesh",
    "के": "ke",
    "का": "ka",
    "को": "ko",
    "चाहिए": "chahiye",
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
    "जोड़": "jod",
    "डाल": "daal",
    "निकाल": "nikal",
    "सिर्फ": "sirf",
    "मात्रा": "quantity",
    "हटा": "hata",
    "भेज": "bhej",
    "दोबारा": "dobara",
    "बवाना": "bawana",
    "गोदाम": "godown",
    "कूल": "cool",
    "वॉर्म": "warm",
    "व्हाइट": "white",
    "व्हाईट": "white",
    "वाइट": "white",
    "पेनल": "panel",
    "बैटर्न": "batten",
    "चाहिये": "chahiye",
    "दीजिए": "do",
    "दीजिये": "do",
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
    "phillips": "philips",
    "fillips": "philips",
    "havels": "havells",
    "havils": "havells",
    "havel": "havells",
    "hevels": "havells",
    "siskaa": "syska",
    "siska": "syska",
    "krompton": "crompton",
    "wott": "watt",
    "vaat": "watt",
    "vaatkul": "watt cool",
    "vatkul": "watt cool",
    "vaath": "watt",
    "vath": "watt",
    "waat": "watt",
    "athara": "18",
    "pandra": "pandrah",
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


_DEVANAGARI_TERMS = dict(sorted(
    {**_HINDI_NUMERALS, **{unicodedata.normalize("NFC", k): v for k, v in DEVANAGARI_WORD_MAP.items()}}.items(),
    key=lambda pair: -len(pair[0]),
))
_DEVANAGARI_RE = re.compile(r"(?<![\u0900-\u097f])(?:" + "|".join(map(re.escape, _DEVANAGARI_TERMS)) + r")(?![\u0900-\u097f])")


def normalize_text(text: str) -> str:
    """Clean and normalize transcript for Hindi Devanagari, Hinglish, and regional NCR accents."""
    t = unicodedata.normalize("NFC", text).translate(DEVANAGARI_DIGITS).lower().strip()
    t = _DEVANAGARI_RE.sub(lambda match: f" {_DEVANAGARI_TERMS[match[0]]} ", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?\s*w)(?=(?:panel|batten|bulb|flood|led)\b)", r"\1 ", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)(?!(?:st|nd|rd|th)\b)([a-z]{2,})\b", r"\1 \2", t)
    t = re.sub(r"\b(?:co|ko|ka|ke|se)-(?=[a-z0-9]+\b)", "ko ", t)
    t = re.sub(r"\b((?:[a-z]+-)?(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety))-(?=[a-z]+\b)", r"\1 ", t)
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


def _has_product_cue(norm_fragment: str, brands: Iterable[str] = ()) -> bool:
    if extract_brand(norm_fragment, brands) or extract_category(norm_fragment) or extract_wattage(norm_fragment):
        return True
    # Exclude customer shop names like "Gupta Light House" or "Gupta Lighthouse"
    if re.search(r"\b(?:light(?!\s*house\b)|lights|bulb|bulbs|lamp|lamps|sku)\b", norm_fragment):
        return True
    return False


def _is_non_item_action_clause(norm_fragment: str, brands: Iterable[str] = ()) -> bool:
    action_only_markers = [
        "credit check", "stock dekho", "godown mein stock", "order banao", "ka order",
        "ke liye", "bawana godown", "bhagirath", "noida",
    ]
    if _has_product_cue(norm_fragment, brands):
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


def split_order_clauses(text: str, brands: Iterable[str] = ()) -> List[str]:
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
        raw_comma_parts = [p.strip() for p in re.split(r",", protected) if p.strip()]
        comma_parts: List[str] = []
        for p in raw_comma_parts:
            p_norm = normalize_text(p)
            p_qty, _, _ = parse_quantity_and_unit(p_norm)
            p_brand = extract_brand(p_norm, brands)
            if comma_parts and p_qty is None and p_brand is None and (
                extract_wattage(p_norm) is not None
                or extract_color_cct(p_norm) is not None
                or extract_category(p_norm) is not None
                or _has_product_cue(p_norm, brands)
                or _is_non_item_action_clause(p_norm, brands)
            ):
                comma_parts[-1] = f"{comma_parts[-1]} {p}".strip()
            else:
                comma_parts.append(p)
        for part in comma_parts:
            # Do not split additive phrases like "5 aur add karo" or "10 piece aur do"
            aur_parts = re.split(
                r"\s+(?:aur(?!\s+(?:add|bhi|jod|jodo|daal|daalo|dal|karo|kar\s+do|chahiye|banao|de|do|bhej|bhejo)\b)|plus|and|tatha|saath\s+mein|&)\s+",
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
                    if _is_non_item_action_clause(norm_sub, brands):
                        continue
                    merged.append(sub_clean)
                candidate_chunks.extend(merged if merged else [part])
            else:
                candidate_chunks.append(part)

    item_clauses = [c for c in candidate_chunks if _has_product_cue(normalize_text(c), brands)]
    return item_clauses if item_clauses else [text.strip()]


def extract_item_target_hints(text: str, brands: Iterable[str] = ()) -> Dict[str, Any]:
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
        "brand": extract_brand(norm, brands),
        "category": extract_category(norm),
        "wattage": extract_wattage(norm),
        "color": extract_color_cct(norm),
        "target_qty": target_qty,
        "target_unit": target_unit,
    }


def extract_intent(text: str) -> str:
    """Determine operational intent from user speech."""
    norm = normalize_text(text)

    line_target_cue = bool(
        re.search(r"\b(?:first|1st|pehla|pehli|second|2nd|doosra|dusra|third|3rd|teesra|last|aakhiri|akhiri|line|item)\b", norm)
        or extract_brand(norm)
        or extract_category(norm)
        or extract_wattage(norm) is not None
    )
    if any(k in norm for k in ["order cancel", "cancel order", "rehne do", "poora cancel", "pura cancel"]):
        return "CANCEL"
    if not line_target_cue and any(k in norm for k in ["cancel karo", "cancel kar do"]):
        return "CANCEL"
    if line_target_cue and re.search(r"\b(?:cancel|cancel karo|cancel kar do)\b", norm):
        return "REMOVE_ITEM"

    if _REPLACEMENT_SEPARATOR.search(norm) or re.search(r"\b(?:instead of|replace)\b", norm):
        return "REPLACE_ITEM"

    if re.search(r"\b(?:hatao|hata do|remove|nikalo|nikal do|delete|uda do)\b", norm):
        return "REMOVE_ITEM"

    if re.search(r"\b(?:item\s+badal|wala\s+item\s+badal|wali\s+item\s+badal|wale\s+item\s+badal|item\s+change|change\s+item)\b", norm):
        return "REPLACE_ITEM"

    if re.search(r"\b(?:badal do|badlo)\b", norm):
        return "CORRECTION" if (re.search(r"\b(?:quantity|qty|pieces?|pcs|sirf|only)\b", norm) and parse_quantity_and_unit(norm)[0] is not None) else "REPLACE_ITEM"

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

    if any(k in norm for k in ["bhi add", "bhi bhejo", "bhi daal do", "add karo", "add kar do", "ek aur", "aur add", "jodo", "add more", "aur jodo"]) or re.search(r"\baur\s+(?:jod|jodo|daal|daalo|dal|dalo|bhej|bhejo|laga|lagao|badha|badhao)(?:\s+(?:do|dijiye))?\b", norm) or norm.startswith("add "):
        return "ADD_ITEM"

    if re.search(
        r"\b(?:sirf|only)\s+\d|\b(\d+(?:\.\d+)?|[a-z]+)\s+nahi\b|\bchange\s+karo\b|\bgalat\s+ho\s+gaya\b|\bwrong\s+quantity\b|(?:\d+(?:\.\d+)?|pieces?|pcs|cartons?|peti)\s+kar\s+do\b",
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


_NUMBER_WORDS = "|".join(map(re.escape, sorted(HINDI_NUMBER_WORDS, key=len, reverse=True)))
_QUANTITY = re.compile(
    rf"\b(?P<number>\d+(?:\.\d+)?(?:\s+(?:sau|hundred|hazaar|hazar|thousand))?|{_NUMBER_WORDS})\b"
    + r"(?:\s+(?P<unit>" + "|".join(UNIT_KEYWORDS) + r")\b)?"
)


def _number_value(token: str) -> QuantityValue:
    known = HINDI_NUMBER_WORDS.get(token)
    if known is not None:
        return known
    parts = token.split()
    if len(parts) == 2:
        return _coerce_qty(float(parts[0]) * HINDI_NUMBER_WORDS[parts[1]])
    return _coerce_qty(float(token))


def quantity_mentions(text: str) -> List[Tuple[QuantityValue, str, bool]]:
    """Return literal quantity candidates after excluding model and routing numbers."""
    cleaned = re.sub(r"\b[a-z0-9]+(?:-[a-z0-9]+){2,}\b", " ", normalize_text(text))
    # For words immediately before a technical unit, remove only recognized cardinals.
    cleaned = _TECHNICAL_NUMBER.sub(
        lambda match: " " if re.match(r"\d", match[0])
        or match[0].split()[0] in HINDI_NUMBER_WORDS else match[0], cleaned
    )
    cleaned = re.sub(r"\b(?:sector|sec|line|item)\s*\d+\b", " ", cleaned)
    if cleaned.strip() != "do":
        cleaned = _strip_imperative_do(cleaned.strip())
    return [
        (_number_value(match["number"]), _detect_unit(cleaned, match["unit"]), bool(match["unit"]))
        for match in _QUANTITY.finditer(cleaned)
    ]


def parse_quantity_and_unit(text: str) -> Tuple[Optional[QuantityValue], str, Optional[QuantityValue]]:
    """Use the corrected quantity or the single explicit quantity in an order line."""
    norm = normalize_text(text)
    correction = re.search(r"\b(?:\d+(?:\.\d+)?|[a-z]+)\s+nahi\s+(.+)$", norm)
    candidates = quantity_mentions(correction[1] if correction else norm)
    if candidates:
        explicit = [candidate for candidate in candidates if candidate[2]]
        qty, unit, _ = (explicit or candidates)[0]
        return qty, unit, qty
    return None, "PCS", None


def split_replacement(text: str) -> Tuple[str, Optional[str]]:
    source, *rest = _REPLACEMENT_SEPARATOR.split(text, maxsplit=1)
    if rest:
        return re.sub(r"^replace\s+", "", source).strip(), rest[0].strip()
    if "instead of" in text:
        target, old = text.split("instead of", 1)
        return old.strip(), target.strip()
    m_rep = re.search(r"\b(?:item\s+)?(?:badal\s+do|badlo|change\s+karo|replace\s+karo)\b", text)
    if m_rep and text[m_rep.end():].strip():
        return text[:m_rep.start()].strip(), text[m_rep.end():].strip()
    return text, None


def extract_wattage(text: str) -> Optional[int]:
    norm = normalize_text(text)
    m = re.search(rf"\b(\d+|{_NUMBER_WORDS})\s*(?:watts?|w|wat|vat)\b", norm)
    return int(_number_value(m[1])) if m else None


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


def extract_brand(text: str, brands: Iterable[str] = ()) -> Optional[str]:
    norm = normalize_text(text)
    matches = []
    for brand in dict.fromkeys([*brands, *KNOWN_BRANDS]):
        key = normalize_text(brand)
        if match := re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", norm):
            matches.append((match.start(), -len(key), brand))
    return min(matches)[2] if matches else None


def extract_category(text: str) -> Optional[str]:
    norm = normalize_text(text)
    for kw, cat in CATEGORY_ALIASES.items():
        if re.search(r"\b" + kw + r"s?\b", norm):
            return cat
    return None


def extract_warehouse_candidate(text: str) -> Optional[str]:
    """Extract warehouse mention (Bawana, Bhagirath Palace, Noida), respecting '<wh> nahi' negations."""
    norm = normalize_text(text)
    norm = re.sub(
        r"\b(?:bawana|bavana|bhagirath(?:\s+palace)?|chandni\s+chowk|noida(?:\s+sec(?:tor)?\s*63)?)(?:\s+(?:godown|depot|hub|warehouse))?\s+nahi\b",
        " ",
        norm,
    )
    if any(k in norm for k in ["bawana", "bavana", "bawana se", "bawana godown"]):
        return "BAWANA"
    if any(k in norm for k in ["bhagirath", "bhagirath palace", "chandni chowk", "delhi hub", "main hub"]):
        return "BHAGIRATH"
    if any(k in norm for k in ["noida", "noida sec 63", "noida godown", "noida depot"]):
        return "NOIDA"
    return None
