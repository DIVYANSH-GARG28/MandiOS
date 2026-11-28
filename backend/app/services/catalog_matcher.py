from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from rapidfuzz import fuzz, process
from app.models.models import Customer, Product, Warehouse

class CatalogMatcher:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id

    def match_customer(self, query_text: str, score_cutoff: float = 65.0) -> Tuple[Optional[Customer], List[Dict[str, Any]], float]:
        """
        Fuzzy match customer using name, aliases, and regional variants.
        Detects ambiguity (e.g. 'Sharma' matching both Sharma Traders & Sharma Electricals).
        """
        customers = self.db.query(Customer).filter(
            Customer.distributor_id == self.distributor_id,
            Customer.is_active == True,
        ).all()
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
        for c in customers:
            terms = [c.name.lower()]
            if c.alias_names:
                terms.extend(a.strip().lower() for a in c.alias_names.split(",") if a.strip())

            # Check distinctive multi-word alias match
            multi_alias_hit = any(" " in term and term in query_lower for term in terms[1:])
            if multi_alias_hit:
                best_score = 99.0
            else:
                # Score against customer name first-token & full name
                name_tokens = [t for t in c.name.lower().split() if len(t) >= 4 and t not in {"traders", "electricals", "electric", "lights", "light", "house", "store", "works", "company", "world", "corporation"}]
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

        # Ambiguity check: if top 2+ candidates have close scores (e.g. Sharma Traders vs Sharma Electricals)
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
    ) -> Tuple[Optional[Product], List[Dict[str, Any]], str]:
        """
        Match product by filtering and fuzzy matching SKU, brand, category, wattage, and CCT.
        Handles ambiguities like Philips 18W Cool White vs Warm White, and returns NOT_FOUND
        for unknown SKUs instead of guessing randomly.
        Returns: (matched_product, clarification_options, match_reason)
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

        query = base_query

        # 1. Filter by Brand if present or detectable
        brands = ["Philips", "Havells", "Syska", "Crompton", "Wipro", "Orient", "Polycab", "Halonix"]
        detected_brand = brand_hint
        if not detected_brand:
            for b in brands:
                if fuzz.partial_ratio(b.lower(), query_text.lower()) >= 85:
                    detected_brand = b
                    break

        if detected_brand:
            query = query.filter(Product.brand.ilike(f"%{detected_brand}%"))

        # 2. Filter by Wattage if present
        if wattage_hint:
            query = query.filter(Product.wattage == wattage_hint)

        # 3. Filter by Category (Panel, Batten, COB, Flood, Street, Strip)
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
        matching_products = query.all()

        # If specific filters matched nothing, return NOT_FOUND if brand/wattage/cat were specified
        if not matching_products:
            if has_spec_filters:
                return None, [], "NOT_FOUND"
            matching_products = base_query.all()

        # If color_hint provided, filter strictly if possible
        if color_hint:
            color_matches = [p for p in matching_products if p.color_cct and color_hint.lower() in p.color_cct.lower()]
            if color_matches:
                matching_products = color_matches

        # Check for ambiguity: e.g. same brand and wattage, but different CCT (Cool White vs Warm White)
        if len(matching_products) > 1 and not color_hint and (detected_brand or wattage_hint or detected_cat):
            ccts = list(set(p.color_cct for p in matching_products if p.color_cct))
            if len(ccts) > 1:
                # Prioritize Cool White / Warm White core SKUs first
                ordered = sorted(
                    matching_products,
                    key=lambda p: (0 if p.color_cct in ("Cool White", "Warm White") else 1, p.id),
                )
                clarification_options = [
                    {
                        "product_id": p.id,
                        "sku": p.sku,
                        "model_name": p.model_name,
                        "brand": p.brand,
                        "category": p.category,
                        "wattage": p.wattage,
                        "color_cct": p.color_cct,
                        "price": float(p.base_price),
                        "pack_size": p.pack_size,
                    }
                    for p in ordered[:4]
                ]
                return None, clarification_options, "CCT_AMBIGUOUS"

        # If exactly one product found
        if len(matching_products) == 1:
            return matching_products[0], [], "EXACT_MATCH"

        # Score remaining candidates against query_text with a minimum confidence cutoff
        scored = []
        for p in matching_products:
            searchable_text = f"{p.brand} {p.wattage}W {p.category} {p.color_cct} {p.model_name} {p.sku} {p.aliases or ''}"
            score = fuzz.token_set_ratio(searchable_text, query_text)
            scored.append((score, p))

        scored.sort(key=lambda x: x[0], reverse=True)

        if scored and (has_spec_filters or scored[0][0] >= 55):
            return scored[0][1], [], "FUZZY_MATCH"

        return None, [], "NOT_FOUND"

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
