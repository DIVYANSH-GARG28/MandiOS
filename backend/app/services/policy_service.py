import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.models.models import BusinessRule, Customer, Inventory


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass
class PolicyEvaluation:
    risk_tier: str  # LOW_RISK_ROUTINE | CLARIFICATION_REQUIRED | HIGH_RISK_EXCEPTION
    requires_approval: bool
    risk_reasons: List[str]
    policy_version: int
    approval_expiry_hours: int
    policy_snapshot_json: str


def get_or_create_business_rules(db: Session, distributor_id: int) -> BusinessRule:
    rule = (
        db.query(BusinessRule)
        .filter(BusinessRule.distributor_id == distributor_id)
        .first()
    )
    if rule is None:
        insert = postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
        db.execute(insert(BusinessRule).values(
            distributor_id=distributor_id,
            version=1,
            routine_max_order_amount=Decimal("100000.00"),
            allowed_routine_tiers="A,B",
            credit_breach_requires_approval=True,
            max_discount_pct=Decimal("5.00"),
            allow_partial_fulfillment=True,
            approval_expiry_hours=24,
            max_stock_age_hours=168,
        ).on_conflict_do_nothing(index_elements=[BusinessRule.distributor_id]))
        rule = db.query(BusinessRule).filter(BusinessRule.distributor_id == distributor_id).one()
    return rule


def evaluate_order_risk(
    db: Session,
    distributor_id: int,
    customer: Optional[Customer],
    total_amount: Decimal,
    stock_sufficient: bool = True,
    inventories: Optional[List[Inventory]] = None,
    has_ambiguous_fields: bool = False,
) -> PolicyEvaluation:
    """Deterministic 3-way risk router bound to tenant-versioned BusinessRule."""
    rule = get_or_create_business_rules(db, distributor_id)
    snapshot = {
        "version": rule.version,
        "routine_max_order_amount": str(rule.routine_max_order_amount),
        "allowed_routine_tiers": rule.allowed_routine_tiers,
        "credit_breach_requires_approval": bool(rule.credit_breach_requires_approval),
        "max_discount_pct": str(rule.max_discount_pct),
        "allow_partial_fulfillment": bool(rule.allow_partial_fulfillment),
        "approval_expiry_hours": rule.approval_expiry_hours,
        "max_stock_age_hours": rule.max_stock_age_hours,
    }
    snapshot_json = json.dumps(snapshot, sort_keys=True)
    reasons: List[str] = []

    if has_ambiguous_fields or customer is None or not stock_sufficient:
        if has_ambiguous_fields:
            reasons.append("Ambiguous or missing order fields require clarification")
        if customer is None:
            reasons.append("Customer account not yet identified")
        if not stock_sufficient:
            reasons.append(
                "Insufficient warehouse stock"
                + (" (partial fulfillment permitted)" if rule.allow_partial_fulfillment else " (partial fulfillment blocked by policy)")
            )
        return PolicyEvaluation(
            risk_tier="CLARIFICATION_REQUIRED",
            requires_approval=False,
            risk_reasons=reasons,
            policy_version=rule.version,
            approval_expiry_hours=rule.approval_expiry_hours,
            policy_snapshot_json=snapshot_json,
        )

    # Check data freshness on inventory snapshots
    if inventories and rule.max_stock_age_hours > 0:
        cutoff = _utcnow_naive() - timedelta(hours=rule.max_stock_age_hours)
        for inv in inventories:
            if inv.updated_at and inv.updated_at.replace(tzinfo=None) < cutoff:
                reasons.append(
                    f"Stale inventory snapshot (> {rule.max_stock_age_hours}h old) for product {inv.product_id}"
                )
                return PolicyEvaluation(
                    risk_tier="CLARIFICATION_REQUIRED",
                    requires_approval=False,
                    risk_reasons=reasons,
                    policy_version=rule.version,
                    approval_expiry_hours=rule.approval_expiry_hours,
                    policy_snapshot_json=snapshot_json,
                )

    projected_balance = customer.outstanding_balance + total_amount
    if projected_balance > customer.credit_limit and rule.credit_breach_requires_approval:
        breach = projected_balance - customer.credit_limit
        reasons.append(f"Credit limit breach of ₹{breach:,.2f}")

    if total_amount > rule.routine_max_order_amount:
        reasons.append(
            f"Order value ₹{total_amount:,.2f} exceeds routine cap ₹{rule.routine_max_order_amount:,.2f}"
        )

    allowed_tiers = {t.strip().upper() for t in (rule.allowed_routine_tiers or "").split(",") if t.strip()}
    cust_tier = (customer.tier or "").strip().upper()
    if allowed_tiers and cust_tier not in allowed_tiers:
        reasons.append(f"Customer Tier '{cust_tier}' requires Owner authorization")

    if reasons:
        return PolicyEvaluation(
            risk_tier="HIGH_RISK_EXCEPTION",
            requires_approval=True,
            risk_reasons=reasons,
            policy_version=rule.version,
            approval_expiry_hours=rule.approval_expiry_hours,
            policy_snapshot_json=snapshot_json,
        )

    return PolicyEvaluation(
        risk_tier="LOW_RISK_ROUTINE",
        requires_approval=False,
        risk_reasons=["Within credit limit, routine cap, tier policy, and verified stock"],
        policy_version=rule.version,
        approval_expiry_hours=rule.approval_expiry_hours,
        policy_snapshot_json=snapshot_json,
    )
