import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.main import app
from app.seed_data import seed_database
from app.services.intake_service import extract_slip_ocr, normalize_ocr_line, set_ocr_provider_for_tests
from tests.conftest import login_headers

client = TestClient(app)


def _render_slip(lines: list[str], *, width: int = 920, blur_radius: float = 0.0, small: bool = False) -> bytes:
    w = 420 if small else width
    h = max(140, 40 + 52 * len(lines)) if not small else max(95, 28 + 34 * len(lines))
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18 if small else 28)
    except Exception:
        font = ImageFont.load_default()
    for idx, text in enumerate(lines):
        y = (16 + idx * 32) if small else (22 + idx * 54)
        draw.text((20, y), text, fill="black", font=font)
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _MergedAndMissingOcr:
    def __init__(self, lines):
        self._lines = lines

    def extract_lines(self, image_path: Path):
        return self._lines


def test_mr05_normalize_ocr_line_splits_tight_merges_without_breaking_skus():
    assert normalize_ocr_line("40Havells 36W Batten") == "40 Havells 36W Batten"
    assert normalize_ocr_line("25Philips18WPanel CoolWhite") == "25 Philips 18W Panel Cool White"
    assert normalize_ocr_line("Havells36WCWBatten") == "Havells 36W CW Batten"
    # Canonical hyphenated SKUs and SO IDs remain intact
    assert normalize_ocr_line("50 PHIL-18W-CW-PNL") == "50 PHIL-18W-CW-PNL"
    assert normalize_ocr_line("SO-2026-00001") == "SO-2026-00001"


def test_mr05_real_rapidocr_tight_merge_and_small_slip_extracts_exact_quantities():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    # Render tight merged line ("40Havells 36W Cool White Batten") like mobile/handwritten OCR joins
    tight_png = _render_slip([
        "Sharma Traders",
        "10 Philips 18W Cool White Panel",
        "40Havells 36W Cool White Batten",
    ])
    res = client.post(
        "/api/v1/intake/slip-ocr",
        headers=op_headers,
        files={"file": ("tight_merge.png", tight_png, "image/png")},
        data={"external_message_id": "mr05.tight.001"},
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    items = payload["voice_response"]["draft"]["items"]
    assert len(items) == 2
    assert any(it["brand"] == "Philips" and it["quantity"] == 10 for it in items)
    assert any(it["brand"] == "Havells" and it["quantity"] == 40 for it in items)

    # Small sub-500px wide slip image should still upscale & decode cleanly via RapidOCR
    small_png = _render_slip([
        "Sharma Traders",
        "15 Philips 18W Cool White Panel",
    ], small=True)
    res_small = client.post(
        "/api/v1/intake/slip-ocr",
        headers=op_headers,
        files={"file": ("small_slip.png", small_png, "image/png")},
        data={"external_message_id": "mr05.small.001"},
    )
    assert res_small.status_code == 200, res_small.text
    small_items = res_small.json()["voice_response"]["draft"]["items"]
    assert len(small_items) == 1
    assert small_items[0]["quantity"] == 15


def test_mr05_high_confidence_missing_zero_or_spike_qty_flags_uncertain_fields():
    seed_database()
    op_headers = login_headers(client, "operator", "1234")

    # Even at 89% line confidence, missing quantity on product line MUST be flagged!
    set_ocr_provider_for_tests(
        _MergedAndMissingOcr([
            ("Sharma Traders", 0.94),
            ("Havells 36W Cool White Batten", 0.89),
        ])
    )
    try:
        ocr_missing = extract_slip_ocr(_render_slip(["Sharma Traders"]), "missing_qty.png")
        assert ocr_missing["mean_confidence"] >= 88.0
        assert any(u["reason"] == "MISSING_OR_ZERO_QUANTITY" for u in ocr_missing["uncertain_fields"])

        res_missing = client.post(
            "/api/v1/intake/slip-ocr",
            headers=op_headers,
            files={"file": ("missing_qty.png", _render_slip(["Sharma Traders"]), "image/png")},
            data={"external_message_id": "mr05.missing.001"},
        )
        assert res_missing.status_code == 200, res_missing.text
        body = res_missing.json()
        assert any(u["reason"] == "MISSING_OR_ZERO_QUANTITY" for u in body["ocr"]["uncertain_fields"])
        assert body["voice_response"]["step"] == "CLARIFICATION"

        # High quantity spike (>=400) flags HIGH_QUANTITY_CHECK even at high confidence
        set_ocr_provider_for_tests(
            _MergedAndMissingOcr([
                ("Sharma Traders", 0.95),
                ("450 Philips 18W Cool White Panel", 0.88),
            ])
        )
        ocr_spike = extract_slip_ocr(_render_slip(["Sharma Traders"]), "spike_qty.png")
        assert any(u["reason"] == "HIGH_QUANTITY_CHECK" for u in ocr_spike["uncertain_fields"])
    finally:
        set_ocr_provider_for_tests(None)
