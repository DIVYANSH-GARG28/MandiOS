import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import begin_immediate_write
from app.models.models import ApprovalRequest, AuditLog, Order, WhatsAppActionToken


class ActionTokenError(ValueError):
    """Raised when a WhatsApp action token is invalid, expired, or replayed."""


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def issue_whatsapp_action_token(
    db: Session,
    distributor_id: int,
    action_type: str,
    target_id: str,
    ttl_minutes: int = 30,
) -> str:
    jti = uuid.uuid4().hex
    now_ts = int(time.time())
    exp_ts = now_ts + (ttl_minutes * 60)
    expires_dt = _utcnow_naive() + timedelta(minutes=ttl_minutes)

    db.add(
        WhatsAppActionToken(
            jti=jti,
            distributor_id=distributor_id,
            action_type=action_type,
            target_id=str(target_id),
            expires_at=expires_dt,
        )
    )
    db.flush()

    payload = {
        "jti": jti,
        "did": distributor_id,
        "act": action_type,
        "tid": str(target_id),
        "exp": exp_ts,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("utf-8")
    sig = hmac.new(settings.SECRET_KEY.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def consume_whatsapp_action_token(
    db: Session,
    token: str,
    expected_action_type: Optional[str] = None,
) -> dict:
    try:
        raw, sig = token.strip().split(".", 1)
    except ValueError as exc:
        raise ActionTokenError("Malformed WhatsApp action token") from exc

    expected_sig = hmac.new(settings.SECRET_KEY.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ActionTokenError("Invalid WhatsApp action token signature")

    try:
        payload = json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))
    except Exception as exc:
        raise ActionTokenError("Malformed WhatsApp action payload") from exc

    if int(time.time()) > int(payload.get("exp", 0)):
        raise ActionTokenError("WhatsApp action token has expired")

    if expected_action_type and payload.get("act") != expected_action_type:
        raise ActionTokenError(f"Action token mismatch: expected {expected_action_type}")

    jti = payload.get("jti")
    did = int(payload.get("did", 0))
    now_naive = _utcnow_naive()

    begin_immediate_write(db)
    cas = db.execute(
        update(WhatsAppActionToken)
        .where(
            WhatsAppActionToken.jti == jti,
            WhatsAppActionToken.distributor_id == did,
            WhatsAppActionToken.used_at == None,  # noqa: E711
            WhatsAppActionToken.expires_at >= now_naive,
        )
        .values(used_at=now_naive)
    )
    if cas.rowcount != 1:
        db.rollback()
        raise ActionTokenError("WhatsApp action token already used, expired, or not found (replay blocked)")
    db.commit()
    return payload


def build_approval_whatsapp_notification(
    db: Session,
    approval: ApprovalRequest,
    user_id: int,
) -> Dict[str, Any]:
    order: Optional[Order] = approval.order
    cust_name = approval.customer.name if approval.customer else "Dealer"
    order_num = order.order_number if order else f"#{approval.order_id}"

    approve_token = issue_whatsapp_action_token(
        db, approval.distributor_id, "APPROVAL_ACTION", str(approval.id), ttl_minutes=30
    )
    reject_token = issue_whatsapp_action_token(
        db, approval.distributor_id, "APPROVAL_ACTION", str(approval.id), ttl_minutes=30
    )

    msg_text = (
        f"[MandiFlow Approval Required]\n"
        f"Order: {order_num} | Dealer: {cust_name}\n"
        f"Amount: ₹{approval.order_amount:,.2f} | Outstanding: ₹{approval.current_outstanding:,.2f} / Limit: ₹{approval.credit_limit:,.2f}\n"
        f"Reason: {approval.reason}\n"
        f"Confirm with Owner PIN via signed action token."
    )
    delivery_status = "SIMULATED_QUEUED" if not settings.WHATSAPP_WEBHOOK_ENABLED else "READY_FOR_WEBHOOK_DISPATCH"

    db.add(
        AuditLog(
            distributor_id=approval.distributor_id,
            entity_type="WHATSAPP_OUTBOUND",
            entity_id=approval.id,
            action="APPROVAL_NOTIFICATION_PREPARED",
            user_id=user_id,
            details=f"Prepared WhatsApp approval notification for {order_num} ({delivery_status})",
        )
    )
    db.commit()

    return {
        "delivery_status": delivery_status,
        "external_provider_status": "BLOCKED_EXTERNAL" if not settings.WHATSAPP_WEBHOOK_ENABLED else "CONFIGURED",
        "message_text": msg_text,
        "approve_token": approve_token,
        "reject_token": reject_token,
        "ttl_minutes": 30,
    }


def build_clarification_whatsapp_notification(
    db: Session,
    distributor_id: int,
    draft_id: str,
    prompt_text: str,
    options: List[Dict[str, Any]],
    user_id: int,
) -> Dict[str, Any]:
    token = issue_whatsapp_action_token(
        db, distributor_id, "CLARIFICATION_SELECT", draft_id, ttl_minutes=30
    )
    lines = [f"[MandiFlow Clarification Needed]", prompt_text]
    for i, opt in enumerate(options, start=1):
        lines.append(f"{i}. {opt.get('label')}")

    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="WHATSAPP_OUTBOUND",
            action="CLARIFICATION_NOTIFICATION_PREPARED",
            user_id=user_id,
            details=f"Prepared WhatsApp clarification notification for draft {draft_id}",
        )
    )
    db.commit()

    return {
        "delivery_status": "SIMULATED_QUEUED" if not settings.WHATSAPP_WEBHOOK_ENABLED else "READY_FOR_WEBHOOK_DISPATCH",
        "message_text": "\n".join(lines),
        "action_token": token,
        "options": options,
        "ttl_minutes": 30,
    }
