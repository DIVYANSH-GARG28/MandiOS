from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from rapidfuzz import fuzz, process
from app.models.models import Customer, Product, Warehouse

class CatalogMatcher:
    def __init__(self, db: Session):
        self.db = db

    def match_customer(self, query_text: str, score_cutoff: float = 65.0) -> Tuple[Optional[Customer], List[Dict[str, Any]], float]:
        """
        Fuzzy match customer using name, aliases, and regional variants.
        Returns: (best_match_customer_or_none, candidates_for_clarification, confidence)
        """
        customers = self.db.query(Customer).filter(Customer.is_active == True).all()
        if not customers:
            return None, [], 0.0

        # Check for direct substring matches of customer names
        query_lower = query_text.lower()
        exact_matches = []
        for c in customers:
            if c.name.lower() in query_lower:
                exact_matches.append(c)

        if len(exact_matches) == 1:
            return exact_matches[0], [], 100.0

        choices = {}
        customer_map = {}
        for c in customers:
            choices[c.name] = c.name
            customer_map[c.name] = c
            if c.alias_names:
                for alias in c.alias_names.split(","):
                    a_clean = alias.strip()
                    if a_clean:
                        choices[f"{c.name} ({a_clean})"] = a_clean
                        customer_map[f"{c.name} ({a_clean})"] = c

        # Extract potential customer phrases (e.g. "Sharma Traders ke liye", "Gupta Ji ko", etc.)
        results = process.extract(
            query_text,
            choices,
            scorer=fuzz.partial_ratio,
            limit=5
        )

        candidates = []
        for match_key, score, key in results:
            if score >= score_cutoff:
                cust = customer_map[key]
                if not any(cand["customer"].id == cust.id for cand in candidates):
                    candidates.append({
                        "customer": cust,
                        "score": score,
                        "matched_string": key
                    })

        if not candidates:
            # Fallback to token set ratio across all customer names
            results_token = process.extract(
                query_text,
                choices,
                scorer=fuzz.token_set_ratio,
                limit=5
            )
            for match_key, score, key in results_token:
                if score >= 60.0:
                    cust = customer_map[key]
                    if not any(cand["customer"].id == cust.id for cand in candidates):
                        candidates.append({
                            "customer": cust,
                            "score": score,
                            "matched_string": key
                        })

        if not candidates:
            return None, [], 0.0

        # Sort by score descending
        candidates.sort(key=lambda x: x["score"], reverse=True)

        # Ambiguity check: if top 2 candidates have close scores (e.g., Sharma Traders vs Sharma Electricals)
        if len(candidates) >= 2:
            top_score = candidates[0]["score"]
            second_score = candidates[1]["score"]
            if (top_score - second_score) < 15 and top_score < 95:
                # Ambiguous! Return both for clarification
                return None, [
                    {
                        "id": c["customer"].id,
                        "name": c["customer"].name,
                        "score": c["score"],
                        "city": c["customer"].city,
                        "outstanding": float(c["customer"].outstanding_balance),
                        "credit_limit": float(c["customer"].credit_limit)
                    }
                    for c in candidates[:3]
                ], candidates[0]["score"]

        # Clear winner
        best = candidates[0]["customer"]
        return best, [], candidates[0]["score"]

    def match_product(
        self,
        query_text: str,
        brand_hint: Optional[str] = None,
        wattage_hint: Optional[int] = None,
        color_hint: Optional[str] = None
    ) -> Tuple[Optional[Product], List[Dict[str, Any]], str]:
        """
        Match product by filtering and fuzzy matching SKU, brand, category, wattage, and CCT.
        Handles ambiguities like Philips 18W Cool White vs Warm White.
        Returns: (matched_product, clarification_options, match_reason)
        """
        query = self.db.query(Product).filter(Product.is_active == True)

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
        for cat in categories:
            if cat.lower() in query_text.lower():
                query = query.filter(Product.category.ilike(f"%{cat}%"))
                break

        matching_products = query.all()

        # If no specific matches, broaden search to all active products
        if not matching_products:
            matching_products = self.db.query(Product).filter(Product.is_active == True).all()

        # If color_hint provided, filter strictly if possible
        if color_hint:
            color_matches = [p for p in matching_products if p.color_cct and color_hint.lower() in p.color_cct.lower()]
            if color_matches:
                matching_products = color_matches

        # Check for ambiguity: e.g. same brand and wattage, but different CCT (Cool White vs Warm White)
        if len(matching_products) > 1 and not color_hint:
            # Check if all top matches differ primarily by color_cct
            ccts = list(set(p.color_cct for p in matching_products if p.color_cct))
            if len(ccts) > 1:
                clarification_options = [
                    {
                        "product_id": p.id,
                        "sku": p.sku,
                        "model_name": p.model_name,
                        "brand": p.brand,
                        "wattage": p.wattage,
                        "color_cct": p.color_cct,
                        "price": float(p.base_price),
                        "pack_size": p.pack_size
                    }
                    for p in matching_products[:4]
                ]
                return None, clarification_options, "CCT_AMBIGUOUS"

        # If exactly one product found
        if len(matching_products) == 1:
            return matching_products[0], [], "EXACT_MATCH"

        # Score remaining candidates against query_text
        scored = []
        for p in matching_products:
            searchable_text = f"{p.brand} {p.wattage}W {p.category} {p.color_cct} {p.model_name} {p.sku} {p.aliases or ''}"
            score = fuzz.token_set_ratio(searchable_text, query_text)
            scored.append((score, p))

        scored.sort(key=lambda x: x[0], reverse=True)

        # If top candidate is confident or has clear specification match
        if scored:
            return scored[0][1], [], "FUZZY_MATCH"

        return None, [], "NOT_FOUND"

    def match_warehouse(self, code_or_name: Optional[str]) -> Optional[Warehouse]:
        """Resolve warehouse by code or name"""
        if not code_or_name:
            # Default to Bawana godown if unspecified
            return self.db.query(Warehouse).filter(Warehouse.code == "BAWANA").first()
        
        code_clean = code_or_name.strip().upper()
        wh = self.db.query(Warehouse).filter(Warehouse.code == code_clean).first()
        if wh:
            return wh
            
        warehouses = self.db.query(Warehouse).filter(Warehouse.is_active == True).all()
        for w in warehouses:
            if fuzz.partial_ratio(w.name.lower(), code_or_name.lower()) >= 80:
                return w
        return warehouses[0] if warehouses else None
