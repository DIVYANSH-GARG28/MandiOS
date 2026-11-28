from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.models.models import Customer, Product, Warehouse, Order
from app.schemas.schemas import (
    VoiceProcessRequest, VoiceProcessResponse, OrderDraft, OrderDraftItem,
    ClarificationOption, StockValidationDetail, CreditValidationDetail
)
from app.services.nlp_parser import (
    normalize_text, extract_intent, parse_quantity_and_unit,
    extract_wattage, extract_color_cct, extract_warehouse_candidate,
    extract_brand, extract_category, extract_order_number
)
from app.services.catalog_matcher import CatalogMatcher
from app.services.validation_service import ValidationService

TWO_PLACES = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


class VoiceService:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id
        self.matcher = CatalogMatcher(db, distributor_id=distributor_id)
        self.validator = ValidationService(db, distributor_id=distributor_id)

    @staticmethod
    def build_resolved_item(product: Product, qty: int, unit: str = "PCS") -> OrderDraftItem:
        """Single shared builder for resolved OrderDraftItem with Decimal pricing & carton math."""
        cartons = None
        piece_qty = qty
        if unit == "CARTON":
            cartons = float(qty)
            piece_qty = int(cartons * product.pack_size)

        unit_price = _q2(product.base_price)
        total_price = _q2(unit_price * piece_qty)
        gst_amount = _q2((total_price * product.gst_rate) / Decimal("100.00"))

        return OrderDraftItem(
            product_id=product.id,
            sku=product.sku,
            brand=product.brand,
            category=product.category,
            wattage=product.wattage,
            color_cct=product.color_cct,
            quantity=piece_qty,
            pack_units=unit,
            cartons=cartons,
            unit_price=unit_price,
            total_price=total_price,
            gst_amount=gst_amount,
            resolved=True,
            notes=f"Pack size: {product.pack_size} pcs/carton",
        )

    @staticmethod
    def recalculate_draft_totals(draft: OrderDraft) -> None:
        subtotal = _q2(sum((i.total_price for i in draft.items), Decimal("0.00")))
        gst_total = _q2(sum((i.gst_amount for i in draft.items), Decimal("0.00")))
        draft.subtotal = subtotal
        draft.gst_amount = gst_total
        draft.total_amount = _q2(subtotal + gst_total)

    def validate_and_build_response(
        self,
        draft: OrderDraft,
        raw_text: str,
        normalized: str,
        intent: str,
    ) -> VoiceProcessResponse:
        """Run stock + credit validation on a complete draft and build standardized response."""
        self.recalculate_draft_totals(draft)

        if not draft.customer_id or not draft.warehouse_id or not draft.items or not draft.items[0].resolved:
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
                validation_messages=[f"Pending: {', '.join(missing)}"],
            )

        item = draft.items[0]
        if item.quantity <= 0:
            return VoiceProcessResponse(
                step="CLARIFICATION",
                speech_response="Kitne pieces ya cartons chahiye? Quantity batayein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
                clarifications=[
                    ClarificationOption(field="quantity", label="10 Pieces", value=10, detail="10 PCS", confidence=100.0),
                    ClarificationOption(field="quantity", label="25 Pieces", value=25, detail="25 PCS", confidence=100.0),
                    ClarificationOption(field="quantity", label="50 Pieces", value=50, detail="50 PCS", confidence=100.0),
                ],
                validation_messages=["Pending: quantity"],
            )

        stock_res = self.validator.check_stock(item.product_id, item.quantity, draft.warehouse_id)
        stock_detail = StockValidationDetail(**stock_res)
        credit_res = self.validator.check_credit(draft.customer_id, draft.total_amount)
        credit_detail = CreditValidationDetail(**credit_res)

        speech_parts = []
        validation_messages = []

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

        requires_approval = bool(credit_res["is_breached"])
        if requires_approval:
            speech_parts.append(
                f"Credit limit breach: ₹{credit_res['outstanding_balance']:,.2f} outstanding plus "
                f"₹{draft.total_amount:,.2f} against ₹{credit_res['credit_limit']:,.2f} limit requires owner approval."
            )
            validation_messages.append("Credit limit exceeded. Owner approval required.")
        else:
            speech_parts.append("Credit verified hai.")
            validation_messages.append("Credit check passed.")

        validation_passed = stock_res["is_sufficient"] and not requires_approval
        step_name = (
            "VALIDATED"
            if validation_passed
            else ("STOCK_ISSUE" if not stock_res["is_sufficient"] else "APPROVAL_REQUIRED")
        )
        can_confirm = stock_res["is_sufficient"] and (validation_passed or requires_approval)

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
            can_confirm=can_confirm,
            requires_approval=requires_approval,
        )

    def process_voice_turn(self, req: VoiceProcessRequest) -> VoiceProcessResponse:
        raw_text = req.text.strip()
        normalized = normalize_text(raw_text)
        intent = extract_intent(raw_text)
        existing_draft = req.existing_draft or OrderDraft()

        # 0. Noise / Unclear input handling (preserve existing draft & transcript)
        if not normalized or len(normalized) < 2:
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="UNCLEAR",
                draft=existing_draft,
            )

        # 1. Handle Cancellation
        if intent == "CANCEL":
            return VoiceProcessResponse(
                step="IDLE",
                speech_response="Order draft cancel kar diya gaya hai. Agla order boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="CANCEL",
                draft=OrderDraft(),
            )

        # 2. Handle Order Status Check ("order status", "SO-2026-00001")
        if intent == "STATUS_CHECK":
            order_num = extract_order_number(raw_text)
            order_obj = None
            base_orders = self.db.query(Order).filter(Order.distributor_id == self.distributor_id)
            if order_num:
                order_obj = base_orders.filter(Order.order_number == order_num).first()
            else:
                cust, _, _ = self.matcher.match_customer(normalized)
                if cust:
                    order_obj = (
                        base_orders
                        .filter(Order.customer_id == cust.id)
                        .order_by(Order.id.desc())
                        .first()
                    )
                else:
                    order_obj = base_orders.order_by(Order.id.desc()).first()

            if order_obj:
                tally_state = order_obj.tally_entry.status if order_obj.tally_entry else "NOT_ENQUEUED"
                msg = (
                    f"Order {order_obj.order_number} ({order_obj.customer.name}) ka status {order_obj.status} hai, "
                    f"amount ₹{order_obj.total_amount:,.2f}, Tally sync: {tally_state}."
                )
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                    validation_messages=[f"Order {order_obj.order_number}: {order_obj.status} (Tally: {tally_state})"],
                )
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Yeh order number nahi mila. Kripya sahi order number boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=existing_draft,
            )

        # 3. Handle Balance Enquiry
        if intent == "BALANCE_ENQUIRY":
            cust, cands, _ = self.matcher.match_customer(normalized)
            if cust:
                msg = f"{cust.name} ka outstanding balance ₹{cust.outstanding_balance:,.2f} hai, aur credit limit ₹{cust.credit_limit:,.2f} hai."
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                    credit_validation=CreditValidationDetail(
                        customer_id=cust.id,
                        credit_limit=cust.credit_limit,
                        outstanding_balance=cust.outstanding_balance,
                        order_amount=Decimal("0.00"),
                        projected_balance=cust.outstanding_balance,
                        breach_amount=Decimal("0.00"),
                        is_breached=False,
                        requires_approval=False,
                    ),
                )
            if cands:
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"Kaunse customer ka balance dekhna hai: {cands[0]['name']} ya {cands[1]['name']}?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                    clarifications=[
                        ClarificationOption(
                            field="customer",
                            label=c["name"],
                            value=c["id"],
                            detail=f"Outstanding: ₹{c['outstanding']:,.2f} | Limit: ₹{c['credit_limit']:,.2f}",
                            confidence=c["score"],
                        )
                        for c in cands
                    ],
                )
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Customer ka naam samajh nahi aaya. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=existing_draft,
            )

        # 4. Handle Stock Enquiry
        if intent == "STOCK_ENQUIRY":
            wattage = extract_wattage(normalized)
            color = extract_color_cct(normalized)
            brand = extract_brand(normalized)
            category = extract_category(normalized)
            prod, prod_cands, reason = self.matcher.match_product(
                normalized,
                brand_hint=brand,
                wattage_hint=wattage,
                color_hint=color,
                category_hint=category,
            )
            wh_code = extract_warehouse_candidate(normalized)
            wh = self.matcher.match_warehouse(wh_code)

            if prod and wh:
                stock_res = self.validator.check_stock(prod.id, 1, wh.id)
                avail = stock_res["available_stock"]
                msg = f"{prod.brand} {prod.model_name} ({prod.color_cct or ''}) {wh.name} mein {avail} pieces available hain."
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                    stock_validation=StockValidationDetail(**stock_res),
                )
            if reason == "CCT_AMBIGUOUS" and prod_cands:
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"{prod_cands[0]['brand']} {prod_cands[0]['wattage']}W mein Warm White chahiye ya Cool White?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                    clarifications=[
                        ClarificationOption(
                            field="product",
                            label=f"{p['brand']} {p['model_name']} ({p['color_cct']})",
                            value=p["product_id"],
                            detail=f"SKU: {p['sku']} | Price: ₹{p['price']:.2f}",
                            confidence=90.0,
                        )
                        for p in prod_cands
                    ],
                )
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Yeh product catalog mein nahi mila. Kripya SKU ya sahi naam boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=existing_draft,
            )

        # 5. Handle Order Confirmation Intent ("Haan, confirm karo")
        if intent == "CONFIRM_INTENT":
            if not existing_draft.customer_id or not existing_draft.items or not existing_draft.items[0].resolved:
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Confirm karne ke liye koi valid order draft maujood nahi hai. Kripya pehle order boliye.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=existing_draft,
                )

            # Re-validate before entering REVIEW (never bypass stock/credit validation)
            validated = self.validate_and_build_response(existing_draft, raw_text, normalized, intent)
            if not validated.can_confirm:
                return validated

            # SPEECH ALONE MUST NEVER EXECUTE FINANCIAL TRANSACTIONS!
            return VoiceProcessResponse(
                step="REVIEW",
                speech_response="Review complete hai. Suraksha ke liye screen par 'Confirm Order' button click karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=validated.draft,
                stock_validation=validated.stock_validation,
                credit_validation=validated.credit_validation,
                validation_passed=validated.validation_passed,
                validation_messages=validated.validation_messages,
                can_confirm=True,
                requires_approval=validated.requires_approval,
            )

        # 6. Build or Update Order Draft
        draft = existing_draft
        clarifications: List[ClarificationOption] = []

        qty, unit, _ = parse_quantity_and_unit(normalized)
        wattage = extract_wattage(normalized)
        color = extract_color_cct(normalized)
        brand = extract_brand(normalized)
        category = extract_category(normalized)
        wh_candidate = extract_warehouse_candidate(normalized)

        # Extract / default warehouse
        if wh_candidate:
            wh = self.matcher.match_warehouse(wh_candidate)
            if wh:
                draft.warehouse_id = wh.id
                draft.warehouse_name = wh.name
                draft.warehouse_code = wh.code
        elif req.selected_warehouse_id and not draft.warehouse_id:
            wh = self.db.query(Warehouse).filter(
                Warehouse.id == req.selected_warehouse_id,
                Warehouse.distributor_id == self.distributor_id,
            ).first()
            if wh:
                draft.warehouse_id = wh.id
                draft.warehouse_name = wh.name
                draft.warehouse_code = wh.code
        elif not draft.warehouse_id:
            bawana = self.matcher.match_warehouse("BAWANA")
            if bawana:
                draft.warehouse_id = bawana.id
                draft.warehouse_name = bawana.name
                draft.warehouse_code = bawana.code

        # Customer matching (if not yet resolved)
        if not draft.customer_id:
            cust, cust_cands, _ = self.matcher.match_customer(normalized)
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
                        confidence=c["score"],
                    ))
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"Multiple customer match hue hain: {cust_cands[0]['name']} ya {cust_cands[1]['name']}?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=clarifications,
                )

        # Handle quantity/unit correction on an already-resolved draft item ("50 nahi, 15 pieces")
        if draft.items and draft.items[0].resolved and (intent == "CORRECTION" or (qty is not None and not brand and not wattage and not category)):
            if qty is not None and draft.items[0].product_id:
                prod = self.db.query(Product).filter(
                    Product.id == draft.items[0].product_id,
                    Product.distributor_id == self.distributor_id,
                ).first()
                if prod:
                    target_unit = unit or draft.items[0].pack_units or "PCS"
                    draft.items = [self.build_resolved_item(prod, qty, target_unit)]
                    return self.validate_and_build_response(draft, raw_text, normalized, intent)

        # Product matching (if no resolved item yet, or user explicitly described a new product)
        product_matched: Optional[Product] = None
        if not draft.items or not draft.items[0].resolved or brand or wattage or category:
            pending_item = draft.items[0] if (draft.items and not draft.items[0].resolved) else None
            eff_brand = brand or (pending_item.brand if pending_item else None)
            eff_wattage = wattage or (pending_item.wattage if pending_item else None)
            eff_category = category or (pending_item.category if pending_item else None)
            eff_qty = qty if qty is not None else (pending_item.quantity if pending_item else 0)
            eff_unit = unit if qty is not None else (pending_item.pack_units if pending_item else "PCS")

            prod, prod_cands, reason = self.matcher.match_product(
                normalized,
                brand_hint=eff_brand,
                wattage_hint=eff_wattage,
                color_hint=color,
                category_hint=eff_category,
            )

            if reason == "CCT_AMBIGUOUS" and prod_cands:
                brand_name = prod_cands[0]["brand"]
                w = prod_cands[0]["wattage"]
                speech_msg = f"{brand_name} {w}W mein Warm White chahiye ya Cool White?"
                for p in prod_cands:
                    clarifications.append(ClarificationOption(
                        field="product",
                        label=f"{p['brand']} {p['model_name']} ({p['color_cct']})",
                        value=p["product_id"],
                        detail=f"SKU: {p['sku']} | Price: ₹{p['price']:.2f}",
                        confidence=90.0,
                    ))
                draft.items = [OrderDraftItem(
                    brand=brand_name,
                    category=eff_category or prod_cands[0].get("category"),
                    wattage=w,
                    quantity=eff_qty,
                    pack_units=eff_unit,
                    resolved=False,
                )]
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=speech_msg,
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=clarifications,
                )

            if prod:
                product_matched = prod
            elif reason == "NOT_FOUND" and (brand or wattage or category or "sku" in normalized or "order" in normalized):
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Yeh product catalog mein nahi mila. Kripya sahi SKU ya product naam boliye ya manually edit karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )

        if product_matched:
            pending_qty = draft.items[0].quantity if (draft.items and draft.items[0].quantity > 0) else 0
            pending_unit = draft.items[0].pack_units if draft.items else "PCS"
            final_qty = qty if qty is not None else pending_qty
            final_unit = unit if qty is not None else pending_unit
            draft.items = [self.build_resolved_item(product_matched, final_qty, final_unit)]

        # If nothing meaningful was extracted at all -> noisy / unclear input
        if not draft.customer_id and not draft.items and not wh_candidate and qty is None:
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="UNCLEAR",
                draft=draft,
            )

        return self.validate_and_build_response(draft, raw_text, normalized, intent)
