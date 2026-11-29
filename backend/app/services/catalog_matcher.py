from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session
from rapidfuzz import fuzz

from app.models.models import Customer, Order, OrderItem, Product, Warehouse
from app.services.learning_service import lookup_active_learned_alias
from app.services.semantic_matcher import rank_products_from_persistent_index, rank_products_semantically

MAX_MATCH_CANDIDATES = 512
PRODUCT_CLARIFICATION_REASONS = (
    "BRAND_AMBIGUOUS", "WATTAGE_AMBIGUOUS", "CCT_AMBIGUOUS", "PRODUCT_AMBIGUOUS",
)


class CatalogMatcher:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id

    def get_customer_product_affinity(self, customer_id: Optional[int]) -> Dict[int, int]:
        """Return historical order quantity per product_id for ranking (never overrides explicit attributes)."""
        if not customer_id:
            return {}
        rows = (
            self.db.query(OrderItem.product_id, func.sum(OrderItem.quantity))
            .join(Order, OrderItem.order_id == Order.id)
            .filter(
                Order.distributor_id == self.distributor_id,
                Order.customer_id == customer_id,
                Order.status != "CANCELLED",
            )
            .group_by(OrderItem.product_id)
            .all()
        )
        return {pid: int(qty or 0) for pid, qty in rows}

    def match_customer(self, query_text: str, score_cutoff: float = 65.0) -> Tuple[Optional[Customer], List[Dict[str, Any]], float]:
        """
        Fuzzy match customer using name, aliases, and regional variants.
        Detects ambiguity (e.g. 'Sharma' matching both Sharma Traders & Sharma Electricals).
        """
        customers = (
            self.db.query(Customer)
            .filter(
                Customer.distributor_id == self.distributor_id,
                Customer.is_active == True,
            )
            .all()
        )
        if not customers:
            return None, [], 0.0

        query_lower = query_text.lower()

        # 1. Exact full-name substring match
        exact_matches = [c for c in customers if c.name.lower() in query_lower]
        if len(exact_matches) == 1:
            return exact_matches[0], [], 100.0
        if len(exact_matches) > 1:
            return None, [
                {
                    "id": c.id,
                    "name": c.name,
                    "score": 100.0,
                    "city": c.city,
                    "outstanding": float(c.outstanding_balance),
                    "credit_limit": float(c.credit_limit),
                }
                for c in exact_matches[:3]
            ], 100.0

        # 2. Score every active customer once (avoiding alias crowding)
        query_tokens = set(query_lower.split())
        candidates = []
        generic_tokens = {
            "traders", "electricals", "electric", "lights", "light",
            "house", "store", "works", "company", "world", "corporation",
        }
        for c in customers:
            terms = [c.name.lower()]
            if c.alias_names:
                terms.extend(a.strip().lower() for a in c.alias_names.split(",") if a.strip())

            multi_alias_hit = any(" " in term and term in query_lower for term in terms[1:])
            if multi_alias_hit:
                best_score = 99.0
            else:
                name_tokens = [
                    t for t in c.name.lower().split()
                    if len(t) >= 4 and t not in generic_tokens
                ]
                token_hit = any(t in query_tokens for t in name_tokens)
                best_score = max(
                    max(fuzz.partial_ratio(term, query_lower) for term in terms),
                    max(fuzz.token_set_ratio(term, query_lower) for term in terms),
                )
                if token_hit:
                    best_score = max(best_score, 90.0)

            if best_score >= score_cutoff:
                candidates.append({"customer": c, "score": best_score})

        if not candidates:
            return None, [], 0.0

        candidates.sort(key=lambda x: x["score"], reverse=True)

        if len(candidates) >= 2:
            top_score = candidates[0]["score"]
            second_score = candidates[1]["score"]
            if (top_score - second_score) < 15:
                return None, [
                    {
                        "id": c["customer"].id,
                        "name": c["customer"].name,
                        "score": c["score"],
                        "city": c["customer"].city,
                        "outstanding": float(c["customer"].outstanding_balance),
                        "credit_limit": float(c["customer"].credit_limit),
                    }
                    for c in candidates[:3]
                ], top_score

        best = candidates[0]["customer"]
        return best, [], candidates[0]["score"]

    def match_product(
        self,
        query_text: str,
        brand_hint: Optional[str] = None,
        wattage_hint: Optional[int] = None,
        color_hint: Optional[str] = None,
        category_hint: Optional[str] = None,
        customer_id: Optional[int] = None,
    ) -> Tuple[Optional[Product], List[Dict[str, Any]], str]:
        """
        Match product by filtering and scoring SKU, brand, category, wattage, and CCT.
        Never invents missing attributes: triggers dynamic clarification across
        distinguishing dimensions (brand -> wattage -> CCT) using optional customer
        history purely to rank candidate ordering.
        """
        base_query = self.db.query(Product).filter(
            Product.distributor_id == self.distributor_id,
            Product.is_active == True,
        )

        # Direct exact SKU match first
        for token in query_text.upper().split():
            clean_tok = token.strip(",.!?")
            if "-" in clean_tok:
                exact_sku = base_query.filter(Product.sku == clean_tok).first()
                if exact_sku:
                    return exact_sku, [], "EXACT_MATCH"

        # Tenant-scoped verified learned alias match (context-customer scoped wins; ignores REVOKED/CONFLICTING)
        if not (brand_hint and wattage_hint and color_hint):
            learned_pid = lookup_active_learned_alias(
                self.db,
                self.distributor_id,
                "PRODUCT",
                query_text.lower(),
                customer_id=customer_id,
            )
            if learned_pid:
                learned_prod = base_query.filter(Product.id == learned_pid).first()
                if learned_prod:
                    return learned_prod, [], "LEARNED_ALIAS_MATCH"

        query = base_query

        tenant_brands = [
            row[0]
            for row in base_query.with_entities(Product.brand).filter(Product.brand.is_not(None)).distinct().all()
            if row[0]
        ]
        default_brands = ["Philips", "Havells", "Syska", "Crompton", "Wipro", "Orient", "Polycab", "Halonix"]
        brands = list(dict.fromkeys([*tenant_brands, *default_brands]))
        detected_brand = brand_hint
        if not detected_brand:
            for b in brands:
                if fuzz.partial_ratio(b.lower(), query_text.lower()) >= 85:
                    detected_brand = b
                    break
        if detected_brand:
            query = query.filter(Product.brand.ilike(f"%{detected_brand}%"))

        if wattage_hint:
            query = query.filter(Product.wattage == wattage_hint)

        categories = ["Panel", "Batten", "COB", "Flood", "Street", "Strip", "Chandelier"]
        detected_cat = category_hint
        if not detected_cat:
            for cat in categories:
                if cat.lower() in query_text.lower() or (cat == "Batten" and "patti" in query_text.lower()):
                    detected_cat = cat
                    break
        if detected_cat:
            query = query.filter(Product.category.ilike(f"%{detected_cat}%"))

        has_spec_filters = bool(detected_brand or wattage_hint or detected_cat)
        if color_hint and has_spec_filters:
            query = query.filter(Product.color_cct.icontains(color_hint, autoescape=True))
        matching_products = query.order_by(Product.id).limit(MAX_MATCH_CANDIDATES + 1).all()

        if not matching_products:
            return None, [], "NOT_FOUND"

        if len(matching_products) > MAX_MATCH_CANDIDATES:
            if not has_spec_filters:
                indexed_ranked = rank_products_from_persistent_index(self.db, self.distributor_id, query_text, top_k=5)
                viable_idx = [(score, p) for score, p in indexed_ranked if score >= 0.42]
                if viable_idx:
                    affinity_large = self.get_customer_product_affinity(customer_id)
                    top_score, top_prod = viable_idx[0]
                    second_score = viable_idx[1][0] if len(viable_idx) > 1 else 0.0
                    if top_score >= 0.58 and (top_score - second_score) >= 0.12 and len(viable_idx) == 1:
                        return top_prod, [], "SEMANTIC_MATCH"
                    ordered_idx = sorted(
                        [p for _, p in viable_idx[:4]],
                        key=lambda p: (-affinity_large.get(p.id, 0), p.id),
                    )
                    return None, [
                        self._candidate(p, history_qty=affinity_large.get(p.id, 0)) for p in ordered_idx
                    ], "CCT_AMBIGUOUS" if len({p.brand for p in ordered_idx}) == 1 and len({p.wattage for p in ordered_idx}) == 1 else "BRAND_AMBIGUOUS"

            # Derive distinguishing options from the full filtered set. A
            # limited prefix can hide other brands, wattages or colours.
            for field, missing, reason in (
                (Product.brand, not detected_brand, "BRAND_AMBIGUOUS"),
                (Product.wattage, not wattage_hint, "WATTAGE_AMBIGUOUS"),
                (Product.color_cct, not color_hint, "CCT_AMBIGUOUS"),
            ):
                if not missing:
                    continue
                representatives = [
                    row[0] for row in query.with_entities(func.min(Product.id)).filter(
                        field.is_not(None)
                    ).group_by(field).order_by(field).limit(5)
                ]
                if len(representatives) > 1:
                    products = {p.id: p for p in base_query.filter(Product.id.in_(representatives))}
                    return None, [
                        self._candidate(products[pid], category_hint=detected_cat) for pid in representatives
                    ], reason
            return None, [self._candidate(p, category_hint=detected_cat) for p in matching_products[:4]], "PRODUCT_AMBIGUOUS"

        if color_hint and not has_spec_filters:
            color_matches = [
                p for p in matching_products
                if p.color_cct and color_hint.lower() in p.color_cct.lower()
            ]
            if color_matches:
                matching_products = color_matches

        if len(matching_products) == 1:
            return matching_products[0], [], "EXACT_MATCH"

        affinity = self.get_customer_product_affinity(customer_id)

        def _serialize_candidate(p: Product) -> Dict[str, Any]:
            return self._candidate(p, history_qty=affinity.get(p.id, 0))

        # Dynamic ambiguity detection across distinguishing attributes (only when spec filters narrowed >1 candidate)
        if has_spec_filters and len(matching_products) > 1:
            distinct_brands = sorted({p.brand for p in matching_products if p.brand})
            distinct_wattages = sorted({p.wattage for p in matching_products if p.wattage is not None})
            distinct_ccts = sorted({p.color_cct for p in matching_products if p.color_cct})

            if not detected_brand and len(distinct_brands) > 1:
                # Rank brands by customer purchase history first, then catalog order
                brand_scores: Dict[str, int] = {b: 0 for b in distinct_brands}
                for p in matching_products:
                    if p.brand in brand_scores:
                        brand_scores[p.brand] += affinity.get(p.id, 0)
                ordered_brands = sorted(distinct_brands, key=lambda b: (-brand_scores[b], b))
                options = []
                for b in ordered_brands[:5]:
                    rep = next(p for p in matching_products if p.brand == b)
                    d = _serialize_candidate(rep)
                    d["brand_qty_history"] = brand_scores[b]
                    options.append(d)
                return None, options, "BRAND_AMBIGUOUS"

            if not wattage_hint and len(distinct_wattages) > 1:
                watt_scores: Dict[int, int] = {w: 0 for w in distinct_wattages}
                for p in matching_products:
                    if p.wattage in watt_scores:
                        watt_scores[p.wattage] += affinity.get(p.id, 0)
                ordered_watts = sorted(distinct_wattages, key=lambda w: (-watt_scores[w], w))
                options = []
                for w in ordered_watts[:5]:
                    rep = next(p for p in matching_products if p.wattage == w)
                    options.append(_serialize_candidate(rep))
                return None, options, "WATTAGE_AMBIGUOUS"

            if not color_hint and len(distinct_ccts) > 1:
                ordered = sorted(
                    matching_products,
                    key=lambda p: (
                        -affinity.get(p.id, 0),
                        0 if p.color_cct in ("Cool White", "Warm White") else 1,
                        p.id,
                    ),
                )
                return None, [_serialize_candidate(p) for p in ordered[:4]], "CCT_AMBIGUOUS"

        # Score remaining candidates against query_text (plus subtle affinity tie-breaker ONLY within close score)
        scored = []
        for p in matching_products:
            searchable_text = f"{p.brand} {p.wattage}W {p.category} {p.color_cct} {p.model_name} {p.sku} {p.aliases or ''}"
            score = fuzz.token_set_ratio(searchable_text, query_text)
            scored.append((score, affinity.get(p.id, 0), p))

        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)

        if scored and (has_spec_filters or scored[0][0] >= 55):
            return scored[0][2], [], "FUZZY_MATCH"

        # Offline semantic matcher fallback (never silently guesses ambiguous attributes)
        semantic_ranked = rank_products_semantically(self.distributor_id, query_text, matching_products, top_k=5, db=self.db)
        viable = [(score, p) for score, p in semantic_ranked if score >= 0.42]
        if viable:
            top_score, top_prod = viable[0]
            second_score = viable[1][0] if len(viable) > 1 else 0.0
            if top_score >= 0.58 and (top_score - second_score) >= 0.12 and len(viable) == 1:
                return top_prod, [], "SEMANTIC_MATCH"
            ordered = sorted(
                [p for _, p in viable[:4]],
                key=lambda p: (-affinity.get(p.id, 0), p.id),
            )
            return None, [_serialize_candidate(p) for p in ordered], "CCT_AMBIGUOUS" if len({p.brand for p in ordered}) == 1 and len({p.wattage for p in ordered}) == 1 else "BRAND_AMBIGUOUS"

        return None, [], "NOT_FOUND"

    @staticmethod
    def _candidate(product: Product, **context) -> Dict[str, Any]:
        return {
            "product_id": product.id,
            "sku": product.sku,
            "model_name": product.model_name,
            "brand": product.brand,
            "category": product.category,
            "wattage": product.wattage,
            "color_cct": product.color_cct,
            "price": float(product.base_price),
            "pack_size": product.pack_size,
            **context,
        }

    def match_warehouse(self, code_or_name: Optional[str]) -> Optional[Warehouse]:
        """Resolve warehouse by code or name"""
        base = self.db.query(Warehouse).filter(
            Warehouse.distributor_id == self.distributor_id,
            Warehouse.is_active == True,
        )
        if not code_or_name:
            return base.filter(Warehouse.code == "BAWANA").first() or base.first()

        code_clean = code_or_name.strip().upper()
        wh = base.filter(Warehouse.code == code_clean).first()
        if wh:
            return wh

        warehouses = base.all()
        for w in warehouses:
            if fuzz.partial_ratio(w.name.lower(), code_or_name.lower()) >= 80:
                return w
        return warehouses[0] if warehouses else None
