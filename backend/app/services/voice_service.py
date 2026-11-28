from decimal import Decimal
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.models.models import Customer, Product, Warehouse, Order, Inventory
from app.schemas.schemas import (
    VoiceProcessRequest, VoiceProcessResponse, OrderDraft, OrderDraftItem,
    ClarificationOption, StockValidationDetail, CreditValidationDetail
)
from app.services.nlp_parser import (
    normalize_text, extract_intent, parse_quantity_and_unit,
    extract_wattage, extract_color_cct, extract_warehouse_candidate
)
from app.services.catalog_matcher import CatalogMatcher
from app.services.validation_service import ValidationService

class VoiceService:
    def __init__(self, db: Session):
        self.db = db
        self.matcher = CatalogMatcher(db)
        self.validator = ValidationService(db)

    def process_voice_turn(self, req: VoiceProcessRequest) -> VoiceProcessResponse:
        raw_text = req.text.strip()
        normalized = normalize_text(raw_text)
        intent = extract_intent(raw_text)

        # 0. Noise / Unclear input handling
        if not normalized or len(normalized) < 2:
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="UNCLEAR",
                draft=req.existing_draft or OrderDraft()
            )

        # 1. Handle Cancellation
        if intent == "CANCEL":
            return VoiceProcessResponse(
                step="IDLE",
                speech_response="Order draft cancel kar diya gaya hai. Agla order boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="CANCEL",
                draft=OrderDraft()
            )

        # 2. Handle Balance Enquiry ("udhaar kitna hai", "Sharma Traders ka balance check karo")
        if intent == "BALANCE_ENQUIRY":
            cust, cands, score = self.matcher.match_customer(normalized)
            if cust:
                msg = f"{cust.name} ka outstanding balance ₹{cust.outstanding_balance:,.2f} hai, aur credit limit ₹{cust.credit_limit:,.2f} hai."
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=req.existing_draft or OrderDraft(),
                    credit_validation=CreditValidationDetail(
                        customer_id=cust.id,
                        credit_limit=cust.credit_limit,
                        outstanding_balance=cust.outstanding_balance,
                        order_amount=Decimal("0.00"),
                        projected_balance=cust.outstanding_balance,
                        breach_amount=Decimal("0.00"),
                        is_breached=False,
                        requires_approval=False
                    )
                )

        # 3. Handle Stock Enquiry ("stock kitna hai", "Philips 18W panel ka stock check karo")
        if intent == "STOCK_ENQUIRY":
            wattage = extract_wattage(normalized)
            color = extract_color_cct(normalized)
            prod, cands, reason = self.matcher.match_product(normalized, wattage_hint=wattage, color_hint=color)
            wh_code = extract_warehouse_candidate(normalized)
            wh = self.matcher.match_warehouse(wh_code)

            if prod and wh:
                stock_res = self.validator.check_stock(prod.id, 1, wh.id)
                avail = stock_res["available_stock"]
                msg = f"{prod.brand} {prod.model_name} {wh.name} mein {avail} pieces available hain."
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=req.existing_draft or OrderDraft(),
                    stock_validation=StockValidationDetail(**stock_res)
                )

        # 4. Handle Order Confirmation Intent ("Haan, confirm karo")
        if intent == "CONFIRM_INTENT":
            draft = req.existing_draft or OrderDraft()
            if not draft.customer_id or not draft.items:
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Confirm karne ke liye koi valid order draft maujood nahi hai. Kripya pehle order boliye.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft
                )
            
            # SPEECH ALONE MUST NEVER EXECUTE FINANCIAL TRANSACTIONS!
            # Move to REVIEW state and instruct user to click Confirm Order button
            return VoiceProcessResponse(
                step="REVIEW",
                speech_response="Review complete hai. Suraksha ke liye screen par 'Confirm Order' button click karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
                can_confirm=True,
                validation_passed=True
            )

        # 5. Build or Update Order Draft
        draft = req.existing_draft or OrderDraft()
        clarifications: List[ClarificationOption] = []

        # Parse quantity and pack units
        qty, unit, _ = parse_quantity_and_unit(normalized)

        # Parse wattage & color
        wattage = extract_wattage(normalized)
        color = extract_color_cct(normalized)

        # Extract warehouse
        wh_candidate = extract_warehouse_candidate(normalized)
        if wh_candidate:
            wh = self.matcher.match_warehouse(wh_candidate)
            if wh:
                draft.warehouse_id = wh.id
                draft.warehouse_name = wh.name
                draft.warehouse_code = wh.code
        elif req.selected_warehouse_id and not draft.warehouse_id:
            wh = self.db.query(Warehouse).filter(Warehouse.id == req.selected_warehouse_id).first()
            if wh:
                draft.warehouse_id = wh.id
                draft.warehouse_name = wh.name
                draft.warehouse_code = wh.code
        elif not draft.warehouse_id:
            # Default to Bawana
            bawana = self.matcher.match_warehouse("BAWANA")
            if bawana:
                draft.warehouse_id = bawana.id
                draft.warehouse_name = bawana.name
                draft.warehouse_code = bawana.code

        # Customer matching (if not yet resolved)
        if not draft.customer_id:
            cust, cust_cands, score = self.matcher.match_customer(normalized)
            if cust:
                draft.customer_id = cust.id
                draft.customer_name = cust.name
            elif cust_cands:
                for c in cust_cands:
                    clarifications.append(ClarificationOption(
                        field="customer",
                        label=c["name"],
                        value=c["id"],
                        detail=f"Outstanding: ₹{c['outstanding']:,.2f} | Limit: ₹{c['credit_limit']:,.2f}",
                        confidence=c["score"]
                    ))
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"Multiple customer match hue hain: {cust_cands[0]['name']} ya {cust_cands[1]['name']}?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=clarifications
                )

        # Handle correction flow (e.g. "50 nahi, 15 pieces")
        if intent == "CORRECTION" and draft.items:
            if qty is not None:
                draft.items[0].quantity = qty
                draft.items[0].pack_units = unit

        # Product matching
        product_matched = None
        # Check if user query matches product or if item already exists
        if not draft.items or not draft.items[0].resolved:
            prod, prod_cands, reason = self.matcher.match_product(
                normalized,
                wattage_hint=wattage,
                color_hint=color
            )

            if reason == "CCT_AMBIGUOUS":
                # E.g. "Philips 18W mein Warm White chahiye ya Cool White?"
                brand_name = prod_cands[0]["brand"]
                w = prod_cands[0]["wattage"]
                speech_msg = f"{brand_name} {w}W mein Warm White chahiye ya Cool White?"
                for p in prod_cands:
                    clarifications.append(ClarificationOption(
                        field="product",
                        label=f"{p['brand']} {p['model_name']} ({p['color_cct']})",
                        value=p["product_id"],
                        detail=f"SKU: {p['sku']} | Price: ₹{p['price']:.2f}",
                        confidence=90.0
                    ))
                # Store partial product hint in draft
                if not draft.items:
                    draft.items = [OrderDraftItem(
                        brand=brand_name,
                        wattage=w,
                        quantity=qty or 50,
                        pack_units=unit or "PCS",
                        resolved=False
                    )]
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=speech_msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=clarifications
                )
            elif prod:
                product_matched = prod
            elif prod_cands:
                for p in prod_cands:
                    clarifications.append(ClarificationOption(
                        field="product",
                        label=f"{p['brand']} {p['model_name']} ({p.get('color_cct', '')})",
                        value=p["product_id"],
                        detail=f"SKU: {p['sku']} | ₹{p['price']:.2f}",
                        confidence=70.0
                    ))
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response="Product clear nahi hai. Kripya niche diye options mein se chunein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=clarifications
                )
        else:
            # If item exists and user specified CCT or color to resolve it
            if color and draft.items and not draft.items[0].resolved:
                # Find matching product with this color
                prod, _, _ = self.matcher.match_product(
                    normalized,
                    wattage_hint=draft.items[0].wattage,
                    color_hint=color
                )
                if prod:
                    product_matched = prod

        # If product was matched, populate or update the draft item
        if product_matched:
            final_qty = qty or (draft.items[0].quantity if draft.items else 50)
            final_unit = unit or (draft.items[0].pack_units if draft.items else "PCS")

            # Handle carton conversion using SKU-specific pack size
            cartons = None
            if final_unit == "CARTON":
                cartons = float(final_qty)
                final_qty = int(cartons * product_matched.pack_size)

            unit_price = product_matched.base_price
            total_price = unit_price * final_qty
            gst_amount = (total_price * product_matched.gst_rate) / Decimal("100.00")

            item = OrderDraftItem(
                product_id=product_matched.id,
                sku=product_matched.sku,
                brand=product_matched.brand,
                wattage=product_matched.wattage,
                color_cct=product_matched.color_cct,
                quantity=final_qty,
                pack_units=final_unit,
                cartons=cartons,
                unit_price=unit_price,
                total_price=total_price,
                gst_amount=gst_amount,
                resolved=True,
                notes=f"Pack size: {product_matched.pack_size} pcs/carton"
            )
            draft.items = [item]

        # Calculate draft totals
        subtotal = sum(i.total_price for i in draft.items)
        gst_total = sum(i.gst_amount for i in draft.items)
        draft.subtotal = subtotal
        draft.gst_amount = gst_total
        draft.total_amount = subtotal + gst_total

        # Validation step
        validation_passed = False
        requires_approval = False
        stock_detail = None
        credit_detail = None
        speech_parts = []
        validation_messages = []

        if draft.customer_id and draft.warehouse_id and draft.items and draft.items[0].resolved:
            item = draft.items[0]
            # 1. Stock validation
            stock_res = self.validator.check_stock(item.product_id, item.quantity, draft.warehouse_id)
            stock_detail = StockValidationDetail(**stock_res)

            if not stock_res["is_sufficient"]:
                avail = stock_res["available_stock"]
                alts = stock_res["alternative_warehouses"]
                if alts:
                    alt_names = [f"{a['warehouse_name']} ({a['available_stock']} pcs)" for a in alts]
                    speech_parts.append(
                        f"{avail} available hain. Partial order ya doosra godown ({', '.join(alt_names)})?"
                    )
                else:
                    speech_parts.append(f"{avail} available hain. Partial order ya doosra godown?")
                validation_messages.append(f"Insufficient stock in {draft.warehouse_name}.")
            else:
                speech_parts.append(f"{item.quantity} pieces available hain.")
                validation_messages.append(f"Stock verified in {draft.warehouse_name}.")

            # 2. Credit validation
            credit_res = self.validator.check_credit(draft.customer_id, draft.total_amount)
            credit_detail = CreditValidationDetail(**credit_res)

            if credit_res["is_breached"]:
                requires_approval = True
                speech_parts.append(
                    f"Credit limit breach: ₹{credit_res['outstanding_balance']:,.2f} outstanding plus "
                    f"₹{draft.total_amount:,.2f} against ₹{credit_res['credit_limit']:,.2f} limit requires owner approval."
                )
                validation_messages.append("Credit limit exceeded. Owner approval required.")
            else:
                speech_parts.append("Credit verified hai.")
                validation_messages.append("Credit check passed.")

            validation_passed = stock_res["is_sufficient"] and not credit_res["is_breached"]

            step_name = "VALIDATED" if validation_passed else ("APPROVAL_REQUIRED" if requires_approval else "STOCK_ISSUE")
            return VoiceProcessResponse(
                step=step_name,
                speech_response=" ".join(speech_parts),
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
                stock_validation=stock_detail,
                credit_validation=credit_detail,
                validation_passed=validation_passed,
                validation_messages=validation_messages,
                can_confirm=validation_passed or requires_approval,
                requires_approval=requires_approval
            )

        # If still building draft
        missing = []
        if not draft.customer_id:
            missing.append("customer")
        if not draft.items or not draft.items[0].resolved:
            missing.append("product")

        return VoiceProcessResponse(
            step="PARSING",
            speech_response="Order draft update ho gaya hai. Agla instruction boliye.",
            transcript=raw_text,
            normalized_text=normalized,
            intent=intent,
            draft=draft,
            validation_messages=[f"Pending: {', '.join(missing)}"]
        )
