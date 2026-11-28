from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy.orm import Session

from app.models.models import AuditLog, Customer, LearnedAlias, Product
from app.services.nlp_parser import normalize_text


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_alias_phrase(phrase: str) -> str:
    norm = normalize_text(phrase or "")
    return norm[:180].strip()


def record_verified_alias(
    db: Session,
    distributor_id: int,
    entity_type: str,
    entity_id: int,
    raw_phrase: str,
    user_id: int,
    source: str = "OWNER_CURATION",
    context_customer_id: Optional[int] = None,
) -> LearnedAlias:
    """
    Persist a tenant-scoped alias ONLY from verified confirmations/curations.
    Detects conflicts if the same phrase already maps to a different active entity.
    """
    etype = entity_type.strip().upper()
    if etype not in ("PRODUCT", "CUSTOMER"):
        raise ValueError("entity_type must be PRODUCT or CUSTOMER")

    phrase_norm = normalize_alias_phrase(raw_phrase)
    if len(phrase_norm) < 2:
        raise ValueError("Alias phrase must contain at least 2 normalized characters.")

    if etype == "PRODUCT":
        target = db.query(Product).filter(Product.id == entity_id, Product.distributor_id == distributor_id).first()
        if not target:
            raise ValueError("Target product not found in distributor")
    else:
        target = db.query(Customer).filter(Customer.id == entity_id, Customer.distributor_id == distributor_id).first()
        if not target:
            raise ValueError("Target customer not found in distributor")

    if context_customer_id is not None:
        ctx_cust = db.query(Customer).filter(
            Customer.id == context_customer_id, Customer.distributor_id == distributor_id
        ).first()
        if not ctx_cust:
            raise ValueError("Context customer not found in distributor")

    same = (
        db.query(LearnedAlias)
        .filter(
            LearnedAlias.distributor_id == distributor_id,
            LearnedAlias.entity_type == etype,
            LearnedAlias.phrase_normalized == phrase_norm,
            LearnedAlias.context_customer_id == context_customer_id,
            LearnedAlias.entity_id == entity_id,
        )
        .first()
    )
    if same:
        same.confidence_count += 1
        if same.status == "REVOKED":
            same.status = "ACTIVE"
            same.revoked_at = None
        db.commit()
        db.refresh(same)
        return same

    # Conflict check against OTHER entity_ids under the same (distributor, entity_type, phrase, context)
    competing = (
        db.query(LearnedAlias)
        .filter(
            LearnedAlias.distributor_id == distributor_id,
            LearnedAlias.entity_type == etype,
            LearnedAlias.phrase_normalized == phrase_norm,
            LearnedAlias.context_customer_id == context_customer_id,
            LearnedAlias.entity_id != entity_id,
            LearnedAlias.status != "REVOKED",
        )
        .all()
    )

    alias_status = "CONFLICTING" if competing else "ACTIVE"
    conflict_note = (
        f"Phrase '{phrase_norm}' conflicts with {len(competing)} other target(s); clarify before auto-selecting."
        if competing
        else None
    )
    for other in competing:
        other.status = "CONFLICTING"
        other.conflict_note = conflict_note

    alias = LearnedAlias(
        distributor_id=distributor_id,
        entity_type=etype,
        entity_id=entity_id,
        phrase_normalized=phrase_norm,
        context_customer_id=context_customer_id,
        source=source,
        confidence_count=1,
        status=alias_status,
        conflict_note=conflict_note,
        created_by_id=user_id,
    )
    db.add(alias)
    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="LEARNING",
            action="LEARNED_ALIAS_RECORDED",
            user_id=user_id,
            details=f"{etype}:{entity_id} <- '{phrase_norm}' ({alias_status}, source={source})",
        )
    )
    db.commit()
    db.refresh(alias)
    return alias


def lookup_active_learned_alias(
    db: Session,
    distributor_id: int,
    entity_type: str,
    query_norm: str,
    customer_id: Optional[int] = None,
) -> Optional[int]:
    """
    Find matching ACTIVE alias entity_id within the distributor boundary.
    Context-customer-specific bindings win over global bindings. REVOKED/CONFLICTING are ignored.
    """
    if not query_norm:
        return None
    active_rows: List[LearnedAlias] = (
        db.query(LearnedAlias)
        .filter(
            LearnedAlias.distributor_id == distributor_id,
            LearnedAlias.entity_type == entity_type,
            LearnedAlias.status == "ACTIVE",
        )
        .all()
    )
    if not active_rows:
        return None

    # Customer-scoped match first, longest phrase first
    if customer_id is not None:
        scoped = sorted(
            [r for r in active_rows if r.context_customer_id == customer_id and r.phrase_normalized in query_norm],
            key=lambda r: (-len(r.phrase_normalized), -r.confidence_count),
        )
        if scoped:
            return scoped[0].entity_id

    global_rows = sorted(
        [r for r in active_rows if r.context_customer_id is None and r.phrase_normalized in query_norm],
        key=lambda r: (-len(r.phrase_normalized), -r.confidence_count),
    )
    if global_rows:
        return global_rows[0].entity_id
    return None


def revoke_learned_alias(db: Session, distributor_id: int, alias_id: int, user_id: int) -> LearnedAlias:
    alias = (
        db.query(LearnedAlias)
        .filter(LearnedAlias.id == alias_id, LearnedAlias.distributor_id == distributor_id)
        .first()
    )
    if not alias:
        raise ValueError("Learned alias not found")
    alias.status = "REVOKED"
    alias.revoked_at = _utcnow_naive()
    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="LEARNING",
            entity_id=alias.id,
            action="LEARNED_ALIAS_REVOKED",
            user_id=user_id,
            details=f"Revoked alias '{alias.phrase_normalized}' -> {alias.entity_type}:{alias.entity_id}",
        )
    )
    db.commit()
    db.refresh(alias)
    return alias
