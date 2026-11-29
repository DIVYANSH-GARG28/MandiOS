import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.models.models import Customer, Order, OrderDraftRecord, Product, User, Warehouse
from app.schemas.schemas import (
    ClarificationOption,
    CreditValidationDetail,
    OrderDraft,
    OrderDraftItem,
    StockValidationDetail,
    VoiceProcessRequest,
    VoiceProcessResponse,
)
from app.services.catalog_matcher import CatalogMatcher, PRODUCT_CLARIFICATION_REASONS
from app.services.learning_service import lookup_active_learned_alias
from app.services.policy_service import evaluate_order_risk
from app.services.speech_service import evaluate_speech_numeric_safety
from app.services.nlp_parser import (
    extract_brand,
    extract_category,
    extract_color_cct,
    extract_intent,
    extract_item_target_hints,
    extract_order_number,
    extract_warehouse_candidate,
    extract_wattage,
    normalize_text,
    parse_quantity_and_unit,
    split_order_clauses,
    split_replacement,
)
from app.services.validation_service import ValidationService

TWO_PLACES = Decimal("0.01")
DRAFT_TTL_HOURS = 24


class DraftConflictError(ValueError):
    """Raised on concurrent/stale draft modification."""


class DraftNotFoundError(ValueError):
    """Raised when persistent draft does not exist or is expired."""


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class VoiceService:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id
        self._mark_audio_quantities = False
        self._audio_derived = False
        self.matcher = CatalogMatcher(db, distributor_id=distributor_id)
        self.validator = ValidationService(db, distributor_id=distributor_id)

    @staticmethod
    def build_resolved_item(product: Product, qty: float | int, unit: str = "PCS") -> OrderDraftItem:
        """Single shared builder for resolved OrderDraftItem with Decimal pricing & carton math."""
        cartons: Optional[float] = None
        if unit == "CARTON":
            cartons = float(qty)
            raw_pieces = Decimal(str(qty)) * Decimal(product.pack_size)
            rounded_pieces = int(raw_pieces.to_integral_value(rounding=ROUND_HALF_UP))
            if abs(raw_pieces - Decimal(rounded_pieces)) > Decimal("0.001"):
                raise ValueError(
                    f"Fractional carton ({qty}) does not convert cleanly into whole pieces for pack size {product.pack_size}."
                )
            piece_qty = rounded_pieces
        else:
            if isinstance(qty, float) and not qty.is_integer():
                raise ValueError("Piece quantities must be whole numbers; use cartons for fractional packs.")
            piece_qty = int(qty)

        unit_price = _q2(product.base_price)
        total_price = _q2(unit_price * Decimal(piece_qty))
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
        subtotal = _q2(sum((Decimal(str(i.total_price)) for i in draft.items), Decimal("0.00")))
        gst_total = _q2(sum((Decimal(str(i.gst_amount)) for i in draft.items), Decimal("0.00")))
        draft.subtotal = subtotal
        draft.gst_amount = gst_total
        draft.total_amount = _q2(subtotal + gst_total)

    def _load_or_init_draft(self, req: VoiceProcessRequest) -> tuple[OrderDraft, Optional[OrderDraftRecord]]:
        draft_id = req.draft_id or (req.existing_draft.draft_id if req.existing_draft else None)
        rec: Optional[OrderDraftRecord] = None

        if draft_id:
            rec = (
                self.db.query(OrderDraftRecord)
                .filter(
                    OrderDraftRecord.id == draft_id,
                    OrderDraftRecord.distributor_id == self.distributor_id,
                    OrderDraftRecord.user_id == req.user_id,
                )
                .first()
            )
            if rec and rec.status not in ("CONVERTED", "CANCELLED") and rec.expires_at >= _utcnow_naive():
                if req.expected_version is not None and rec.version != req.expected_version:
                    raise DraftConflictError(
                        f"Draft version mismatch (expected {req.expected_version}, current {rec.version}). Reload latest draft."
                    )
                hydrated = OrderDraft.model_validate_json(rec.payload_json)
                hydrated.draft_id = rec.id
                hydrated.version = rec.version
                hydrated.expires_at = rec.expires_at
                return hydrated, rec
            elif req.expected_version is not None:
                raise DraftNotFoundError("Order draft expired or no longer active.")

        if req.existing_draft:
            return req.existing_draft.model_copy(deep=True), None
        return OrderDraft(), None

    def get_active_draft_record(self, user_id: int) -> Optional[OrderDraftRecord]:
        return (
            self.db.query(OrderDraftRecord)
            .filter(
                OrderDraftRecord.distributor_id == self.distributor_id,
                OrderDraftRecord.user_id == user_id,
                OrderDraftRecord.status.notin_(["CONVERTED", "CANCELLED"]),
                OrderDraftRecord.expires_at >= _utcnow_naive(),
            )
            .order_by(OrderDraftRecord.updated_at.desc())
            .first()
        )

    def _persist_draft(
        self,
        draft: OrderDraft,
        rec: Optional[OrderDraftRecord],
        user_id: int,
        step_name: str,
        transcript: str,
        force_cancel: bool = False,
    ) -> OrderDraft:
        user_exists = (
            self.db.query(User.id)
            .filter(User.id == user_id, User.distributor_id == self.distributor_id)
            .first()
        )
        if not user_exists:
            return draft

        now = _utcnow_naive()
        expires_at = now + timedelta(hours=DRAFT_TTL_HOURS)

        if force_cancel:
            if rec is not None:
                self._update_draft(rec, status="CANCELLED", version=rec.version + 1, last_transcript=transcript)
            return draft

        if not draft.customer_id and not draft.items and rec is None:
            return draft

        self._flag_quantity_review(draft)
        draft.status = step_name if step_name in ("DRAFT", "CLARIFICATION", "VALIDATED", "REVIEW") else "DRAFT"
        if rec is None:
            new_id = str(uuid.uuid4())
            draft.draft_id = new_id
            draft.version = 1
            draft.expires_at = expires_at
            rec = OrderDraftRecord(
                id=new_id,
                distributor_id=self.distributor_id,
                user_id=user_id,
                customer_id=draft.customer_id,
                warehouse_id=draft.warehouse_id,
                status=draft.status,
                version=1,
                payload_json=draft.model_dump_json(),
                last_transcript=transcript,
                expires_at=expires_at,
            )
            self.db.add(rec)
            self.db.commit()
        else:
            draft.draft_id = rec.id
            draft.version = rec.version + 1
            draft.expires_at = expires_at
            self._update_draft(
                rec, customer_id=draft.customer_id, warehouse_id=draft.warehouse_id,
                status=draft.status, version=draft.version, payload_json=draft.model_dump_json(),
                last_transcript=transcript, expires_at=expires_at,
            )

        return draft

    def _update_draft(self, rec: OrderDraftRecord, **values) -> None:
        updated = self.db.execute(
            update(OrderDraftRecord).where(
                OrderDraftRecord.id == rec.id, OrderDraftRecord.distributor_id == self.distributor_id,
                OrderDraftRecord.version == rec.version,
            ).values(**values)
        )
        if updated.rowcount != 1:
            self.db.rollback()
            raise DraftConflictError("Draft modified concurrently. Reload latest draft.")
        self.db.commit()

    def _mentioned_brands(self, text: str) -> list[str]:
        # Lookup only terms present in this turn, using a tenant-scoped functional index.
        tokens = text.split()[:120]
        phrases = {
            " ".join(tokens[i:i + size]).strip(".,!?")
            for i in range(len(tokens)) for size in range(1, min(4, len(tokens) - i) + 1)
        }
        return [
            row[0] for row in self.db.query(Product.brand).filter(
                Product.distributor_id == self.distributor_id, Product.is_active.is_(True),
                func.lower(Product.brand).in_(phrases),
            ).distinct()
        ]

    @staticmethod
    def _find_target_item_index(
        items: List[OrderDraftItem], norm_text: str, brands: list[str] | None = None
    ) -> Optional[int]:
        if not items:
            return None
        hints = extract_item_target_hints(norm_text, (brands or []) + [it.brand for it in items if it.brand])
        idx = hints["index_hint"]
        if idx is not None:
            return (len(items) - 1 if idx == -1 else idx) if idx < len(items) else None
        skus = [i for i, item in enumerate(items) if item.sku and item.sku.lower() in norm_text.split()]
        if skus:
            return skus[0] if len(skus) == 1 else None

        matches = [
            i for i, item in enumerate(items)
            if (not hints["brand"] or (item.brand or "").lower() == hints["brand"].lower())
            and (not hints["category"] or hints["category"].lower() in (item.category or "").lower())
            and (hints["wattage"] is None or hints["wattage"] == item.wattage)
            and (not hints["color"] or hints["color"].lower() == (item.color_cct or "").lower())
            and (hints["target_qty"] is None or hints["target_qty"] == (
                item.cartons if hints["target_unit"] == "CARTON" else item.quantity
            ))
        ]
        return matches[0] if len(matches) == 1 else None

    def _ensure_warehouse(self, draft: OrderDraft, normalized: str, selected_warehouse_id: Optional[int]) -> None:
        wh_candidate = extract_warehouse_candidate(normalized)
        if wh_candidate:
            wh = self.matcher.match_warehouse(wh_candidate)
            if wh:
                draft.warehouse_id = wh.id
                draft.warehouse_name = wh.name
                draft.warehouse_code = wh.code
        elif selected_warehouse_id and not draft.warehouse_id:
            wh = (
                self.db.query(Warehouse)
                .filter(Warehouse.id == selected_warehouse_id, Warehouse.distributor_id == self.distributor_id)
                .first()
            )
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

    def _flag_quantity_review(self, draft: OrderDraft) -> None:
        if self._mark_audio_quantities:
            for item in draft.items:
                item.quantity_needs_review = True
        elif self._audio_derived:
            for item in draft.items:
                if (item.quantity or 0) <= 0:
                    item.quantity_needs_review = True

    def _preparse_items_during_customer_clarification(
        self,
        raw_text: str,
        brands: List[str],
        draft: OrderDraft,
    ) -> None:
        """Preserve parsed order lines when pausing to disambiguate a multi-match customer."""
        clauses = split_order_clauses(raw_text, brands)
        parsed_items: List[OrderDraftItem] = []
        for raw_clause in clauses:
            c_norm = normalize_text(raw_clause)
            c_qty, c_unit, _ = parse_quantity_and_unit(c_norm)
            c_brand = extract_brand(c_norm, brands)
            c_watt = extract_wattage(c_norm)
            c_color = extract_color_cct(c_norm)
            c_cat = extract_category(c_norm)
            if not (c_brand or c_watt or c_cat or "light" in c_norm or "sku" in c_norm):
                continue
            prod, prod_cands, reason = self._resolve_single_clause(
                c_norm,
                eff_brand=c_brand,
                eff_wattage=c_watt,
                eff_color=c_color,
                eff_category=c_cat,
                customer_id=None,
            )
            if prod:
                try:
                    eff_qty = c_qty if c_qty is not None else 0
                    item = self.build_resolved_item(prod, eff_qty, c_unit if eff_qty else "PCS")
                    parsed_items.append(item)
                except ValueError:
                    continue
            elif reason in PRODUCT_CLARIFICATION_REASONS and prod_cands:
                parsed_items.append(OrderDraftItem(
                    brand=c_brand,
                    category=c_cat or prod_cands[0].get("category_hint", prod_cands[0]["category"]),
                    wattage=c_watt,
                    color_cct=c_color,
                    quantity=int(c_qty) if c_qty is not None and float(c_qty).is_integer() else 0,
                    pack_units=c_unit,
                    cartons=float(c_qty) if (c_qty is not None and c_unit == "CARTON") else None,
                    resolved=False,
                ))
        if parsed_items:
            draft.items = parsed_items
            self._flag_quantity_review(draft)
            self.recalculate_draft_totals(draft)

    def validate_and_build_response(
        self,
        draft: OrderDraft,
        raw_text: str,
        normalized: str,
        intent: str,
        rec: Optional[OrderDraftRecord] = None,
        user_id: int = 1,
        persist: bool = True,
    ) -> VoiceProcessResponse:
        """Run full multi-item stock + credit validation and persist draft state."""
        self.recalculate_draft_totals(draft)

        # Check pending unresolved items first
        pending_idx = next((idx for idx, it in enumerate(draft.items) if not it.resolved), None)
        if not draft.customer_id or not draft.warehouse_id or not draft.items or pending_idx is not None:
            missing = []
            if not draft.customer_id:
                missing.append("customer")
            if not draft.items or pending_idx is not None:
                missing.append("product")
            persisted = self._persist_draft(draft, rec, user_id, "DRAFT", raw_text) if persist else draft
            return VoiceProcessResponse(
                step="PARSING",
                speech_response="Order draft update ho gaya hai. Agla instruction boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=persisted,
                validation_messages=[f"Pending: {', '.join(missing)}"],
            )

        self._flag_quantity_review(draft)
        if any(item.quantity_needs_review for item in draft.items):
            persisted = self._persist_draft(draft, rec, user_id, "CLARIFICATION", raw_text) if persist else draft
            return VoiceProcessResponse(
                step="CLARIFICATION",
                speech_response="Audio ki quantity aur unit har flagged line par verify karein.",
                transcript=raw_text, normalized_text=normalized, intent=intent, draft=persisted,
                validation_messages=["Verify the quantity and unit on each flagged audio line."],
            )

        # Zero qty check
        zero_idx = next((idx for idx, it in enumerate(draft.items) if it.quantity <= 0), None)
        if zero_idx is not None:
            persisted = self._persist_draft(draft, rec, user_id, "CLARIFICATION", raw_text) if persist else draft
            return VoiceProcessResponse(
                step="CLARIFICATION",
                speech_response="Kitne pieces ya cartons chahiye? Quantity batayein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=persisted,
                clarifications=[
                    ClarificationOption(field="quantity", label="10 Pieces", value=10, detail="10 PCS", confidence=100.0, item_index=zero_idx),
                    ClarificationOption(field="quantity", label="25 Pieces", value=25, detail="25 PCS", confidence=100.0, item_index=zero_idx),
                    ClarificationOption(field="quantity", label="50 Pieces", value=50, detail="50 PCS", confidence=100.0, item_index=zero_idx),
                ],
                validation_messages=["Pending: quantity"],
            )

        # Aggregate duplicate product quantities across lines before checking stock
        agg_qty: Dict[int, int] = {}
        for it in draft.items:
            if it.product_id:
                agg_qty[it.product_id] = agg_qty.get(it.product_id, 0) + it.quantity

        item_validations: List[StockValidationDetail] = []
        first_insufficient: Optional[StockValidationDetail] = None
        for pid, needed_qty in agg_qty.items():
            st = StockValidationDetail(**self.validator.check_stock(pid, needed_qty, draft.warehouse_id))
            item_validations.append(st)
            if not st.is_sufficient and first_insufficient is None:
                first_insufficient = st

        stock_detail = first_insufficient or (item_validations[0] if item_validations else None)
        all_stock_ok = all(iv.is_sufficient for iv in item_validations)

        credit_res = self.validator.check_credit(draft.customer_id, draft.total_amount)
        credit_detail = CreditValidationDetail(**credit_res)

        speech_parts: List[str] = []
        validation_messages: List[str] = []

        if not all_stock_ok and first_insufficient is not None:
            avail = first_insufficient.available_stock
            alts = first_insufficient.alternative_warehouses
            if alts:
                alt_names = [f"{a['warehouse_name']} ({a['available_stock']} pcs)" for a in alts]
                speech_parts.append(
                    f"{first_insufficient.sku}: {avail} available hain. Partial order ya doosra godown ({', '.join(alt_names)})?"
                )
            else:
                speech_parts.append(f"{first_insufficient.sku}: {avail} available hain. Partial order ya doosra godown?")
            validation_messages.append(f"Insufficient stock for {first_insufficient.sku} in {draft.warehouse_name}.")
        else:
            if len(draft.items) == 1:
                speech_parts.append(f"{draft.items[0].quantity} pieces available hain.")
            else:
                total_pcs = sum(it.quantity for it in draft.items)
                speech_parts.append(f"Sabhi {len(draft.items)} items ({total_pcs} pieces total) stock mein available hain.")
            validation_messages.append(f"Stock verified in {draft.warehouse_name}.")

        customer_obj = self.db.query(Customer).filter(
            Customer.id == draft.customer_id,
            Customer.distributor_id == self.distributor_id,
        ).first()
        policy_eval = evaluate_order_risk(
            self.db,
            distributor_id=self.distributor_id,
            customer=customer_obj,
            total_amount=draft.total_amount,
            stock_sufficient=all_stock_ok,
        )
        requires_approval = policy_eval.requires_approval
        if requires_approval:
            if credit_res["is_breached"]:
                speech_parts.append(
                    f"Credit limit breach: ₹{credit_res['outstanding_balance']:,.2f} outstanding plus "
                    f"₹{draft.total_amount:,.2f} against ₹{credit_res['credit_limit']:,.2f} limit requires owner approval."
                )
            else:
                speech_parts.append(f"Policy rule ({'; '.join(policy_eval.risk_reasons)}) ke kaaran owner approval zaroori hai.")
            validation_messages.extend(policy_eval.risk_reasons)
        else:
            speech_parts.append("Credit verified hai.")
            validation_messages.append("Credit check passed.")

        validation_passed = all_stock_ok and not requires_approval
        step_name = (
            "VALIDATED"
            if validation_passed
            else ("STOCK_ISSUE" if not all_stock_ok else "APPROVAL_REQUIRED")
        )
        can_confirm = all_stock_ok and (validation_passed or requires_approval)

        persisted = (
            self._persist_draft(
                draft,
                rec,
                user_id,
                "VALIDATED" if can_confirm else "DRAFT",
                raw_text,
            )
            if persist
            else draft
        )

        return VoiceProcessResponse(
            step=step_name,
            speech_response=" ".join(speech_parts),
            transcript=raw_text,
            normalized_text=normalized,
            intent=intent,
            draft=persisted,
            stock_validation=stock_detail,
            item_validations=item_validations,
            credit_validation=credit_detail,
            validation_passed=validation_passed,
            validation_messages=validation_messages,
            can_confirm=can_confirm,
            requires_approval=requires_approval,
            risk_tier=policy_eval.risk_tier,
            risk_reasons=policy_eval.risk_reasons,
        )

    def _resolve_single_clause(
        self,
        clause_norm: str,
        eff_brand: Optional[str] = None,
        eff_wattage: Optional[int] = None,
        eff_color: Optional[str] = None,
        eff_category: Optional[str] = None,
        customer_id: Optional[int] = None,
    ) -> tuple[Optional[Product], List[Dict[str, Any]], str]:
        return self.matcher.match_product(
            clause_norm,
            brand_hint=eff_brand or extract_brand(clause_norm, self._mentioned_brands(clause_norm)),
            wattage_hint=eff_wattage or extract_wattage(clause_norm),
            color_hint=eff_color or extract_color_cct(clause_norm),
            category_hint=eff_category or extract_category(clause_norm),
            customer_id=customer_id,
        )

    @staticmethod
    def build_product_clarification(
        reason: str,
        prod_cands: List[Dict[str, Any]],
        item_idx: int,
    ) -> tuple[str, List[ClarificationOption]]:
        if reason == "BRAND_AMBIGUOUS":
            brands = [p["brand"] for p in prod_cands]
            speech = f"Kaunsa brand chahiye: {', '.join(brands[:4])}?"
            options = [
                ClarificationOption(
                    field="attribute_brand",
                    label=p["brand"],
                    value=p["brand"],
                    detail=(
                        f"{p['category']} (e.g. {p['wattage']}W)"
                        + (" • Frequent choice" if p.get("brand_qty_history", 0) > 0 else "")
                    ),
                    confidence=90.0,
                    item_index=item_idx,
                )
                for p in prod_cands
            ]
            return speech, options

        if reason == "WATTAGE_AMBIGUOUS":
            brand_name = prod_cands[0]["brand"]
            watts = [f"{p['wattage']}W" for p in prod_cands if p.get("wattage") is not None]
            speech = f"{brand_name} mein kitne watt chahiye: {', '.join(watts[:4])}?"
            options = [
                ClarificationOption(
                    field="attribute_wattage",
                    label=f"{p['brand']} {p['wattage']}W",
                    value=p["wattage"],
                    detail=f"{p['category']} | Price from ₹{p['price']:.2f}",
                    confidence=90.0,
                    item_index=item_idx,
                )
                for p in prod_cands
            ]
            return speech, options

        brand_name = prod_cands[0]["brand"]
        w = prod_cands[0]["wattage"]
        speech = (
            "Kaunsa exact SKU ya model chahiye? Catalog se select karein."
            if reason == "PRODUCT_AMBIGUOUS"
            else f"{brand_name} {w}W mein Warm White chahiye ya Cool White?"
        )
        options = [
            ClarificationOption(
                field="product",
                label=f"{p['brand']} {p['model_name']} ({p['color_cct']})",
                value=p["product_id"],
                detail=f"SKU: {p['sku']} | Price: ₹{p['price']:.2f}",
                confidence=90.0,
                item_index=item_idx,
            )
            for p in prod_cands
        ]
        return speech, options

    def process_voice_turn(self, req: VoiceProcessRequest) -> VoiceProcessResponse:
        raw_text = req.text.strip()
        normalized = normalize_text(raw_text)
        intent = extract_intent(raw_text)
        draft, draft_rec = self._load_or_init_draft(req)
        brands = self._mentioned_brands(normalized)
        previous_review = any(item.quantity_needs_review for item in draft.items)
        self._audio_derived = bool(req.audio_derived)
        transcript_numeric_flag = (
            bool(evaluate_speech_numeric_safety(raw_text, confidence=100.0, language="hi")[1])
            if req.audio_derived
            else False
        )
        self._mark_audio_quantities = (
            bool(req.audio_uncertain)
            or transcript_numeric_flag
            or (previous_review and intent in ("CREATE_ORDER", "CORRECTION", "ADD_ITEM", "REPLACE_ITEM"))
        )
        if req.audio_derived and draft.items and intent in ("CANCEL", "REMOVE_ITEM", "REPLACE_ITEM"):
            return VoiceProcessResponse(
                step="CLARIFICATION", transcript=raw_text, normalized_text=normalized, intent=intent, draft=draft,
                speech_response="Review and type the draft edit before applying it.",
                validation_messages=["Verify the edit in the transcript before applying it to this draft."],
            )

        # 0. Noise / Unclear input handling
        if not normalized or len(normalized) < 2:
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="UNCLEAR",
                draft=draft,
            )

        # 1. Handle Full Cancellation
        if intent == "CANCEL":
            self._persist_draft(draft, draft_rec, req.user_id, "CANCELLED", raw_text, force_cancel=True)
            return VoiceProcessResponse(
                step="IDLE",
                speech_response="Order draft cancel kar diya gaya hai. Agla order boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="CANCEL",
                draft=OrderDraft(),
            )

        # 2. Handle Order Status Check
        if intent == "STATUS_CHECK":
            order_num = extract_order_number(raw_text)
            base_orders = self.db.query(Order).filter(Order.distributor_id == self.distributor_id)
            if order_num:
                order_obj = base_orders.filter(Order.order_number == order_num).first()
            else:
                cust, _, _ = self.matcher.match_customer(normalized)
                if cust:
                    order_obj = base_orders.filter(Order.customer_id == cust.id).order_by(Order.id.desc()).first()
                else:
                    order_obj = base_orders.order_by(Order.id.desc()).first()

            if order_obj:
                tally_state = order_obj.tally_entry.status if order_obj.tally_entry else "NOT_ENQUEUED"
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=(
                        f"Order {order_obj.order_number} ({order_obj.customer.name}) ka status {order_obj.status} hai, "
                        f"amount ₹{order_obj.total_amount:,.2f}, Tally sync: {tally_state}."
                    ),
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    validation_messages=[f"Order {order_obj.order_number}: {order_obj.status} (Tally: {tally_state})"],
                )
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Yeh order number nahi mila. Kripya sahi order number boliye.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
            )

        # 3. Handle Balance Enquiry
        if intent == "BALANCE_ENQUIRY":
            cust, cands, _ = self.matcher.match_customer(normalized)
            if cust:
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=f"{cust.name} ka outstanding balance ₹{cust.outstanding_balance:,.2f} hai, aur credit limit ₹{cust.credit_limit:,.2f} hai.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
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
                    draft=draft,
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
                draft=draft,
            )

        # 4. Handle Order Summary ("Total batao" / "Bill kitna hua") without altering items
        if intent == "ORDER_SUMMARY":
            if not draft.items:
                return VoiceProcessResponse(
                    step="PARSING" if draft.customer_id else "IDLE",
                    speech_response="Abhi draft mein koi item nahi hai.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )
            self.recalculate_draft_totals(draft)
            item_parts = [
                " ".join(
                    p
                    for p in [
                        it.brand or "",
                        f"{it.wattage}W" if it.wattage else "",
                        it.category or it.sku or "Item",
                        f"({it.quantity} pcs)",
                    ]
                    if p
                )
                for it in draft.items
            ]
            has_unresolved = any(not it.resolved for it in draft.items)
            if has_unresolved or not draft.customer_id:
                persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=(
                        f"Draft summary ({draft.customer_name or 'Customer pending'}, {draft.warehouse_name or 'Warehouse pending'}): "
                        f"{'; '.join(item_parts)}. Grand Total ₹{draft.total_amount:,.2f} (abhi kuch items clarify karne baaki hain)."
                    ),
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=persisted,
                    can_confirm=False,
                )
            validated = self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
            validated.speech_response = (
                f"{draft.customer_name} ke draft mein {len(draft.items)} item(s) hain ({'; '.join(item_parts)}), "
                f"Grand Total ₹{validated.draft.total_amount:,.2f} ({draft.warehouse_name}). "
                + validated.speech_response
            )
            return validated

        # 5. Handle Stock Enquiry
        if intent == "STOCK_ENQUIRY":
            prod, prod_cands, reason = self._resolve_single_clause(normalized)
            wh = self.matcher.match_warehouse(extract_warehouse_candidate(normalized))
            if prod and wh:
                stock_res = self.validator.check_stock(prod.id, 1, wh.id)
                avail = stock_res["available_stock"]
                return VoiceProcessResponse(
                    step="RESOLVING",
                    speech_response=f"{prod.brand} {prod.model_name} ({prod.color_cct or ''}) {wh.name} mein {avail} pieces available hain.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    stock_validation=StockValidationDetail(**stock_res),
                )
            if reason == "CCT_AMBIGUOUS" and prod_cands:
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"{prod_cands[0]['brand']} {prod_cands[0]['wattage']}W mein Warm White chahiye ya Cool White?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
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
                step="CLARIFICATION" if reason in PRODUCT_CLARIFICATION_REASONS else "FAILED",
                speech_response=(
                    "Stock check ke liye brand, wattage, rang ya exact SKU batayein."
                    if reason in PRODUCT_CLARIFICATION_REASONS
                    else "Yeh product catalog mein nahi mila. Kripya SKU ya sahi naam boliye."
                ),
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
            )

        # 5. Handle Order Confirmation Intent ("Haan, confirm karo")
        if intent == "CONFIRM_INTENT":
            if not draft.customer_id or not draft.items or any(not it.resolved for it in draft.items):
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Confirm karne ke liye koi valid order draft maujood nahi hai. Kripya pehle order boliye.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )

            validated = self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
            if not validated.can_confirm:
                return validated

            persisted = self._persist_draft(validated.draft, draft_rec, req.user_id, "REVIEW", raw_text)
            # SPEECH ALONE MUST NEVER EXECUTE FINANCIAL TRANSACTIONS!
            return VoiceProcessResponse(
                step="REVIEW",
                speech_response="Review complete hai. Suraksha ke liye screen par 'Confirm Order' button click karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=persisted,
                stock_validation=validated.stock_validation,
                item_validations=validated.item_validations,
                credit_validation=validated.credit_validation,
                validation_passed=validated.validation_passed,
                validation_messages=validated.validation_messages,
                can_confirm=True,
                requires_approval=validated.requires_approval,
            )

        # 6. Remove Targeted Item from Existing Multi-Item Draft
        if intent == "REMOVE_ITEM":
            if not draft.items:
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Draft mein koi item nahi hai jo hataya ja sake.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )
            target_idx = self._find_target_item_index(draft.items, normalized, brands)
            if target_idx is None:
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response="Kaunsa item hatana hai? Line select karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                    clarifications=[
                        ClarificationOption(
                            field="remove_item",
                            label=f"#{i + 1}: {it.brand or ''} {it.wattage or ''}W ({it.quantity} PCS)",
                            value=i,
                            detail=it.sku or "Unresolved",
                            confidence=90.0,
                            item_index=i,
                        )
                        for i, it in enumerate(draft.items)
                    ],
                )
            removed = draft.items.pop(target_idx)
            self.recalculate_draft_totals(draft)
            if not draft.items:
                persisted = self._persist_draft(draft, draft_rec, req.user_id, "DRAFT", raw_text)
                return VoiceProcessResponse(
                    step="PARSING",
                    speech_response=f"{removed.sku or 'Item'} hata diya gaya hai. Naya item boliye.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=persisted,
                )
            return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)

        # 6B. Switch Warehouse ("Dusre godown se bhej do" / "Noida se bhej do")
        if intent == "SWITCH_WAREHOUSE":
            if not draft.items:
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Pehle order items add karein, phir godown select karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )
            explicit_wh_code = extract_warehouse_candidate(normalized)
            selected_wh: Optional[Warehouse] = None
            if explicit_wh_code:
                selected_wh = self.matcher.match_warehouse(explicit_wh_code)
            else:
                other_whs = (
                    self.db.query(Warehouse)
                    .filter(
                        Warehouse.distributor_id == self.distributor_id,
                        Warehouse.id != (draft.warehouse_id or 0),
                    )
                    .all()
                )
                req_by_prod: Dict[int, int] = {}
                for it in draft.items:
                    if it.resolved and it.product_id:
                        req_by_prod[it.product_id] = req_by_prod.get(it.product_id, 0) + (it.quantity or 0)
                best_score = (-1, -1)
                for cand_wh in other_whs:
                    full_ok = 1
                    min_ratio_or_avail = 0
                    for pid, needed in req_by_prod.items():
                        st = self.validator.check_stock(pid, needed, cand_wh.id)
                        if not st["is_sufficient"]:
                            full_ok = 0
                        min_ratio_or_avail += min(st["available_stock"], needed)
                    cand_score = (full_ok, min_ratio_or_avail)
                    if cand_score > best_score:
                        best_score = cand_score
                        selected_wh = cand_wh

            if selected_wh:
                draft.warehouse_id = selected_wh.id
                draft.warehouse_name = selected_wh.name
                draft.warehouse_code = selected_wh.code
                validated = self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
                validated.speech_response = f"Warehouse badal kar {selected_wh.name} kar diya gaya hai. {validated.speech_response}"
                return validated

            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Koi doosra godown uplabdh nahi mila.",
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=draft,
            )

        # 7. Ensure Warehouse & Customer before Item Operations
        self._ensure_warehouse(draft, normalized, req.selected_warehouse_id)

        if not draft.customer_id:
            cust, cust_cands, _ = self.matcher.match_customer(normalized)
            if cust:
                draft.customer_id = cust.id
                draft.customer_name = cust.name
            elif cust_cands:
                if intent in ("CREATE_ORDER", "ADD_ITEM") and not draft.items:
                    self._preparse_items_during_customer_clarification(raw_text, brands, draft)
                persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response=f"Multiple customer match hue hain: {cust_cands[0]['name']} ya {cust_cands[1]['name']}?",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=persisted,
                    clarifications=[
                        ClarificationOption(
                            field="customer",
                            label=c["name"],
                            value=c["id"],
                            detail=f"Outstanding: ₹{c['outstanding']:,.2f} | Limit: ₹{c['credit_limit']:,.2f}",
                            confidence=c["score"],
                        )
                        for c in cust_cands
                    ],
                )

        # 8. Resolve Clarification Pending Item First (without overwriting other items or hijacking meta-intents)
        pending_idx = next((idx for idx, it in enumerate(draft.items) if not it.resolved), None)
        if pending_idx is not None and intent in ("CREATE_ORDER", "CORRECTION"):
            pending_item = draft.items[pending_idx]
            qty_ans, unit_ans, _ = parse_quantity_and_unit(normalized)
            color_ans = extract_color_cct(normalized)
            explicit_brand = extract_brand(normalized, brands)
            explicit_watt = extract_wattage(normalized)
            explicit_cat = extract_category(normalized)
            has_learned_ans = lookup_active_learned_alias(
                self.db, self.distributor_id, "PRODUCT", normalized, customer_id=draft.customer_id
            )
            if (
                qty_ans is not None
                or color_ans
                or explicit_brand
                or explicit_watt
                or explicit_cat
                or has_learned_ans
            ):
                brand_ans = explicit_brand or pending_item.brand
                wattage_ans = explicit_watt or pending_item.wattage
                category_ans = explicit_cat or pending_item.category

                prod, prod_cands, reason = self._resolve_single_clause(
                    normalized,
                    eff_brand=brand_ans,
                    eff_wattage=wattage_ans,
                    eff_color=color_ans,
                    eff_category=category_ans,
                    customer_id=draft.customer_id,
                )
                if prod:
                    if qty_ans is not None:
                        final_qty, final_unit = qty_ans, unit_ans
                    elif pending_item.pack_units == "CARTON" and pending_item.cartons:
                        final_qty, final_unit = pending_item.cartons, "CARTON"
                    else:
                        final_qty, final_unit = pending_item.quantity, (pending_item.pack_units or "PCS")
                    try:
                        draft.items[pending_idx] = self.build_resolved_item(prod, final_qty, final_unit)
                    except ValueError as err:
                        return VoiceProcessResponse(
                            step="FAILED",
                            speech_response=str(err),
                            transcript=raw_text,
                            normalized_text=normalized,
                            intent=intent,
                            draft=draft,
                        )
                    return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
                if reason in PRODUCT_CLARIFICATION_REASONS and prod_cands:
                    pending_item.brand = brand_ans
                    pending_item.wattage = wattage_ans
                    pending_item.category = category_ans
                    speech_msg, opts = self.build_product_clarification(reason, prod_cands, pending_idx)
                    persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                    return VoiceProcessResponse(
                        step="CLARIFICATION",
                        speech_response=speech_msg,
                        transcript=raw_text,
                        normalized_text=normalized,
                        intent=intent,
                        draft=persisted,
                        clarifications=opts,
                    )

        # 9. Targeted Quantity/Unit/Product Correction on Existing Resolved Draft
        qty_global, unit_global, _ = parse_quantity_and_unit(normalized)
        brand_global = extract_brand(normalized, brands)
        wattage_global = extract_wattage(normalized)
        category_global = extract_category(normalized)

        has_resolved = any(it.resolved for it in draft.items)
        if has_resolved and intent in ("CORRECTION", "REPLACE_ITEM"):
            old_clause, new_clause = split_replacement(normalized) if intent == "REPLACE_ITEM" else (normalized, None)
            target_idx = self._find_target_item_index(draft.items, old_clause, brands)
            if target_idx is None:
                persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                return VoiceProcessResponse(
                    step="CLARIFICATION",
                    speech_response="Kaunse item ko badalna hai? Item select karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=persisted,
                    clarifications=[
                        ClarificationOption(
                            field="target_item",
                            label=f"#{i + 1}: {it.brand or ''} {it.wattage or ''}W ({it.quantity} PCS)",
                            value=i,
                            detail=it.sku,
                            confidence=90.0,
                            item_index=i,
                        )
                        for i, it in enumerate(draft.items)
                    ],
                )

            target_it = draft.items[target_idx]
            if intent == "REPLACE_ITEM":
                rep_clause = new_clause or ""
                rep_brand = extract_brand(rep_clause, brands)
                rep_watt = extract_wattage(rep_clause)
                rep_cat = extract_category(rep_clause)
                rep_color = extract_color_cct(rep_clause)
                has_rep_cue = bool(rep_brand or rep_watt or rep_cat or rep_color)

                if not has_rep_cue:
                    old_desc = " ".join(
                        p
                        for p in [
                            target_it.brand or "",
                            f"{target_it.wattage}W" if target_it.wattage else "",
                            target_it.category or target_it.sku or "Item",
                        ]
                        if p
                    )
                    draft.items[target_idx] = OrderDraftItem(
                        quantity=target_it.quantity,
                        pack_units=target_it.pack_units or "PCS",
                        cartons=target_it.cartons,
                        resolved=False,
                    )
                    self.recalculate_draft_totals(draft)
                    persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                    return VoiceProcessResponse(
                        step="CLARIFICATION",
                        speech_response=f"Item #{target_idx + 1} ({old_desc}) ki jagah kaunsa product chahiye? Brand aur wattage boliye.",
                        transcript=raw_text,
                        normalized_text=normalized,
                        intent=intent,
                        draft=persisted,
                    )

                replacement_prod, rep_cands, rep_reason = self._resolve_single_clause(
                    rep_clause,
                    eff_brand=rep_brand,
                    eff_wattage=rep_watt,
                    eff_color=rep_color,
                    eff_category=rep_cat,
                    customer_id=draft.customer_id,
                )
                if replacement_prod:
                    if target_it.pack_units == "CARTON" and target_it.cartons:
                        new_qty, new_unit = target_it.cartons, "CARTON"
                    else:
                        new_qty, new_unit = target_it.quantity, (target_it.pack_units or "PCS")
                    if new_clause:
                        q_rep, u_rep, _ = parse_quantity_and_unit(rep_clause)
                        if q_rep is not None:
                            new_qty, new_unit = q_rep, u_rep
                    draft.items[target_idx] = self.build_resolved_item(replacement_prod, new_qty, new_unit)
                    return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
                if rep_reason in PRODUCT_CLARIFICATION_REASONS and rep_cands:
                    draft.items[target_idx] = OrderDraftItem(
                        brand=rep_brand,
                        category=rep_cat or rep_cands[0].get("category_hint", rep_cands[0]["category"]),
                        wattage=rep_watt,
                        color_cct=rep_color,
                        quantity=target_it.quantity,
                        pack_units=target_it.pack_units or "PCS",
                        cartons=target_it.cartons,
                        resolved=False,
                    )
                    speech_msg, opts = self.build_product_clarification(rep_reason, rep_cands, target_idx)
                    persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
                    return VoiceProcessResponse(
                        step="CLARIFICATION",
                        speech_response=speech_msg,
                        transcript=raw_text,
                        normalized_text=normalized,
                        intent=intent,
                        draft=persisted,
                        clarifications=opts,
                    )

                return VoiceProcessResponse(
                    step="CLARIFICATION", transcript=raw_text, normalized_text=normalized, intent=intent, draft=draft,
                    speech_response="Replacement SKU nahi mila. Brand, wattage ya SKU dobara batayein.",
                )

            if qty_global is not None and target_it.product_id:
                prod = self.db.query(Product).filter(
                    Product.id == target_it.product_id,
                    Product.distributor_id == self.distributor_id,
                ).first()
                if prod:
                    target_unit = unit_global if unit_global != "PCS" or "piece" in normalized or "pcs" in normalized else (target_it.pack_units or "PCS")
                    if "carton" in normalized or "peti" in normalized or "box" in normalized:
                        target_unit = "CARTON"
                    elif "piece" in normalized or "pcs" in normalized or "nag" in normalized:
                        target_unit = "PCS"
                    try:
                        draft.items[target_idx] = self.build_resolved_item(prod, qty_global, target_unit)
                    except ValueError as err:
                        return VoiceProcessResponse(
                            step="FAILED",
                            speech_response=str(err),
                            transcript=raw_text,
                            normalized_text=normalized,
                            intent=intent,
                            draft=draft,
                        )
                    return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)

        # Single-item bare qty follow-up without product cues ("15 pieces karo" / "25 pieces")
        if has_resolved and intent != "ADD_ITEM" and qty_global is not None and not brand_global and not wattage_global and not category_global:
            target_idx = self._find_target_item_index(draft.items, normalized, brands)
            if target_idx is not None and draft.items[target_idx].product_id:
                prod = self.db.query(Product).filter(
                    Product.id == draft.items[target_idx].product_id,
                    Product.distributor_id == self.distributor_id,
                ).first()
                if prod:
                    try:
                        draft.items[target_idx] = self.build_resolved_item(prod, qty_global, unit_global or "PCS")
                    except ValueError as err:
                        return VoiceProcessResponse(
                            step="FAILED",
                            speech_response=str(err),
                            transcript=raw_text,
                            normalized_text=normalized,
                            intent=intent,
                            draft=draft,
                        )
                    return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)

        # 10. Multi-Clause Order Creation / Item Addition
        clauses = split_order_clauses(raw_text, brands)
        if req.audio_derived and draft.items and intent == "CREATE_ORDER":
            return VoiceProcessResponse(
                step="CLARIFICATION", transcript=raw_text, normalized_text=normalized, intent=intent, draft=draft,
                speech_response="An active draft exists. Review the transcript and type the intended edit.",
            )
        append_mode = (
            intent == "ADD_ITEM"
            or (has_resolved and any(k in normalized for k in ["add", "bhi", "ek aur", "plus", "jodo"]))
        )
        new_items: List[OrderDraftItem] = list(draft.items) if append_mode else []

        pending_clarifications: List[ClarificationOption] = []
        clarification_speech = ""

        for raw_clause in clauses:
            c_norm = normalize_text(raw_clause)
            c_qty, c_unit, _ = parse_quantity_and_unit(c_norm)
            c_brand = extract_brand(c_norm, brands)
            c_watt = extract_wattage(c_norm)
            c_color = extract_color_cct(c_norm)
            c_cat = extract_category(c_norm)
            has_learned = lookup_active_learned_alias(
                self.db, self.distributor_id, "PRODUCT", c_norm, customer_id=draft.customer_id
            )

            if not (c_brand or c_watt or c_cat or "light" in c_norm or "sku" in c_norm or has_learned or (append_mode and c_qty is not None)):
                continue

            prod, prod_cands, reason = self._resolve_single_clause(
                c_norm,
                eff_brand=c_brand,
                eff_wattage=c_watt,
                eff_color=c_color,
                eff_category=c_cat,
                customer_id=draft.customer_id,
            )

            if append_mode and intent == "ADD_ITEM" and c_qty is not None and not has_learned:
                has_reference = c_brand or c_watt or c_color or c_cat
                matching_line = self._find_target_item_index(new_items, c_norm, brands)
                if matching_line is not None and (has_reference or prod is None):
                    existing_line = new_items[matching_line]
                    if existing_line.resolved and existing_line.product_id:
                        prod = self.db.query(Product).filter(
                            Product.id == existing_line.product_id,
                            Product.distributor_id == self.distributor_id,
                        ).first()
                        reason = "DRAFT_CONTEXT_MATCH"
                elif not has_reference and len(new_items) > 1:
                    return VoiceProcessResponse(
                        step="CLARIFICATION", transcript=raw_text, normalized_text=normalized, intent=intent, draft=draft,
                        speech_response="Kaunse item ki quantity badhani hai? Brand, wattage ya line number batayein.",
                    )

            if reason in PRODUCT_CLARIFICATION_REASONS and prod_cands:
                item_idx = len(new_items)
                clarification_speech, pending_clarifications = self.build_product_clarification(
                    reason, prod_cands, item_idx
                )
                new_items.append(OrderDraftItem(
                    brand=c_brand,
                    category=c_cat or prod_cands[0].get("category_hint", prod_cands[0]["category"]),
                    wattage=c_watt,
                    color_cct=c_color,
                    quantity=int(c_qty) if c_qty is not None and float(c_qty).is_integer() else 0,
                    pack_units=c_unit,
                    cartons=float(c_qty) if (c_qty is not None and c_unit == "CARTON") else None,
                    resolved=False,
                ))
                continue

            if prod:
                eff_qty = c_qty if c_qty is not None else 0
                try:
                    if c_unit == "CARTON":
                        resolved_it = self.build_resolved_item(prod, eff_qty, "CARTON")
                    elif eff_qty == 0:
                        resolved_it = self.build_resolved_item(prod, 0, "PCS")
                    else:
                        resolved_it = self.build_resolved_item(prod, eff_qty, c_unit)
                    # If appending/combining same SKU + pack_units inside an ADD_ITEM turn, check or append line cleanly
                    if append_mode:
                        existing_same = next(
                            (x for x in new_items if x.product_id == resolved_it.product_id and x.resolved),
                            None,
                        )
                        if existing_same and intent == "ADD_ITEM":
                            new_total_pcs = existing_same.quantity + resolved_it.quantity
                            updated_it = self.build_resolved_item(prod, new_total_pcs, "PCS")
                            idx_rep = new_items.index(existing_same)
                            new_items[idx_rep] = updated_it
                        else:
                            new_items.append(resolved_it)
                    else:
                        new_items.append(resolved_it)
                except ValueError as err:
                    return VoiceProcessResponse(
                        step="FAILED",
                        speech_response=str(err),
                        transcript=raw_text,
                        normalized_text=normalized,
                        intent=intent,
                        draft=draft,
                    )
            elif reason == "NOT_FOUND":
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Yeh product catalog mein nahi mila. Kripya sahi SKU ya product naam boliye ya manually edit karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )

        if new_items:
            # If user had 1 item and issued a brand-new different SKU without 'add', keep prior items ONLY in append_mode;
            # otherwise replace draft items with parsed clauses (preserving multi-clause turns!)
            if not append_mode and has_resolved and len(clauses) == 1:
                # If a different SKU was spoken while existing draft already had items, append when user didn't start a fresh customer
                if draft.items and brand_global is not None:
                    same_customer_context = not self.matcher.match_customer(normalized)[0]
                    if same_customer_context and len(new_items) == 1 and all(
                        existing.product_id != new_items[0].product_id for existing in draft.items if existing.resolved
                    ):
                        new_items = list(draft.items) + new_items
            draft.items = new_items

        if pending_clarifications:
            self.recalculate_draft_totals(draft)
            persisted = self._persist_draft(draft, draft_rec, req.user_id, "CLARIFICATION", raw_text)
            return VoiceProcessResponse(
                step="CLARIFICATION",
                speech_response=clarification_speech,
                transcript=raw_text,
                normalized_text=normalized,
                intent=intent,
                draft=persisted,
                clarifications=pending_clarifications,
            )

        if not draft.customer_id and not draft.items and qty_global is None:
            return VoiceProcessResponse(
                step="FAILED",
                speech_response="Awaaz clear nahi aayi. Dobara boliye ya manually edit karein.",
                transcript=raw_text,
                normalized_text=normalized,
                intent="UNCLEAR",
                draft=draft,
            )

        # If a non-empty order instruction contained quantity/order wording yet matched zero catalog items -> NOT_FOUND
        if not draft.items and (qty_global is not None or "order" in normalized):
            _, _, fallback_reason = self._resolve_single_clause(normalized)
            if fallback_reason == "NOT_FOUND":
                return VoiceProcessResponse(
                    step="FAILED",
                    speech_response="Yeh product catalog mein nahi mila. Kripya sahi SKU ya product naam boliye ya manually edit karein.",
                    transcript=raw_text,
                    normalized_text=normalized,
                    intent=intent,
                    draft=draft,
                )

        return self.validate_and_build_response(draft, raw_text, normalized, intent, rec=draft_rec, user_id=req.user_id)
