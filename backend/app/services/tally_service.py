import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
from xml.sax.saxutils import escape

import httpx
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import AuditLog, Customer, Order, TallyQueue


class TallyLeaseConflictError(ValueError):
    """Raised when another active worker currently holds the lease for a Tally queue entry."""


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def validate_tally_endpoint(endpoint_url: str) -> str:
    """SSRF-safe validation ensuring Tally HTTP XML traffic targets allowlisted local hosts only."""
    parsed = urlparse((endpoint_url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid Tally endpoint URL: '{endpoint_url}'")
    host = parsed.hostname.lower()
    allowed = {h.strip().lower() for h in settings.TALLY_ALLOWLIST_HOSTS if h.strip()}
    if host not in allowed:
        raise ValueError(f"SSRF guard: host '{host}' is not in TALLY_ALLOWLIST_HOSTS {sorted(allowed)}")
    return endpoint_url.strip()


def parse_tally_xml_response(xml_body: str) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Safely parse Tally HTTP XML import response (<CREATED>, <ALTERED>, <LINEERROR>).
    Rejects DOCTYPE/ENTITY declarations to prevent XXE.
    """
    if not xml_body or not xml_body.strip():
        return False, "Empty response body from Tally endpoint", None
    if re.search(r"<!DOCTYPE|<!ENTITY", xml_body, re.IGNORECASE):
        return False, "Rejected unsafe XML response containing DOCTYPE/ENTITY", None

    try:
        root = ET.fromstring(xml_body)
    except ET.ParseError as exc:
        return False, f"Malformed XML response from Tally: {exc}", None

    line_error_el = root.find(".//LINEERROR")
    if line_error_el is not None and (line_error_el.text or "").strip():
        return False, f"TALLY_LINEERROR: {line_error_el.text.strip()}", None

    created = int((root.findtext(".//CREATED") or "0").strip() or 0)
    altered = int((root.findtext(".//ALTERED") or "0").strip() or 0)
    errors = int((root.findtext(".//ERRORS") or "0").strip() or 0)
    vch_guid = (root.findtext(".//VCHGUID") or root.findtext(".//LASTVCHID") or "").strip() or None

    if errors > 0 and (created == 0 and altered == 0):
        return False, f"Tally reported {errors} import error(s)", None
    if created > 0 or altered > 0:
        return True, None, vch_guid
    return False, "Tally response did not confirm CREATED or ALTERED count", None


def generate_tally_sales_order_xml(
    order: Order,
    customer: Customer,
    items: List[Dict[str, Any]],
    warehouse_name: Optional[str] = None,
    company_name: Optional[str] = None,
) -> str:
    """
    Constructs compliant Tally XML import envelope for Sales Order voucher
    with dynamic godown mapping and interstate IGST vs intrastate CGST/SGST tax split.
    """
    vch_date = order.created_at.strftime("%Y%m%d") if order.created_at else _utcnow_naive().strftime("%Y%m%d")
    cust_name = escape(customer.name)
    order_num = escape(order.order_number)
    godown = escape(
        warehouse_name
        or (order.warehouse.name if getattr(order, "warehouse", None) else "Main Location")
    )
    company = escape(company_name or settings.TALLY_COMPANY_NAME)
    cust_state = (customer.state or "").strip()
    is_intrastate = cust_state.lower() == settings.TALLY_SOURCE_STATE.strip().lower()

    header_lines = [
        "<ENVELOPE>",
        "  <HEADER>",
        "    <TALLYREQUEST>Import Data</TALLYREQUEST>",
    ]
    if settings.TALLY_SIMULATION_MODE:
        header_lines.append("    <SIMULATION>TRUE</SIMULATION>")
        header_lines.append("    <COMMENT>MandiFlow OS Simulated Tally Prime XML Sync</COMMENT>")
    header_lines.append("  </HEADER>")

    xml_lines = header_lines + [
        "  <BODY>",
        "    <IMPORTDATA>",
        "      <REQUESTDESC>",
        "        <REPORTNAME>Vouchers</REPORTNAME>",
        "        <STATICVARIABLES>",
        f"          <SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY>",
        "        </STATICVARIABLES>",
        "      </REQUESTDESC>",
        "      <REQUESTDATA>",
        '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
        '          <VOUCHER VCHTYPE="Sales Order" ACTION="Create" OBJVIEW="Invoice Voucher View">',
        f"            <DATE>{vch_date}</DATE>",
        "            <VOUCHERTYPENAME>Sales Order</VOUCHERTYPENAME>",
        f"            <VOUCHERNUMBER>{order_num}</VOUCHERNUMBER>",
        f"            <PARTYLEDGERNAME>{cust_name}</PARTYLEDGERNAME>",
        f"            <BASICBUYERNAME>{cust_name}</BASICBUYERNAME>",
        "            <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>",
        f"            <PLACEOFSUPPLY>{escape(cust_state or settings.TALLY_SOURCE_STATE)}</PLACEOFSUPPLY>",
        f"            <NARRATION>Auto-generated from MandiFlow OS (Order: {order_num})</NARRATION>",
        "            <!-- Inventory Entries -->",
    ]

    for it in items:
        prod_name = escape(f"{it['product'].brand} {it['product'].model_name} ({it['product'].sku})")
        qty = it["quantity"]
        rate = float(it["unit_price"])
        amount = float(it["total_price"])
        unit = it.get("pack_units", "PCS")

        xml_lines.extend([
            "            <ALLINVENTORYENTRIES.LIST>",
            f"              <STOCKITEMNAME>{prod_name}</STOCKITEMNAME>",
            "              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>",
            f"              <RATE>{rate:.2f}/{unit}</RATE>",
            f"              <AMOUNT>-{amount:.2f}</AMOUNT>",
            f"              <ACTUALQTY>{qty} {unit}</ACTUALQTY>",
            f"              <BILLEDQTY>{qty} {unit}</BILLEDQTY>",
            "              <BATCHALLOCATIONS.LIST>",
            f"                <GODOWNNAME>{godown}</GODOWNNAME>",
            "                <BATCHNAME>Primary</BATCHNAME>",
            f"                <AMOUNT>-{amount:.2f}</AMOUNT>",
            f"                <ACTUALQTY>{qty} {unit}</ACTUALQTY>",
            f"                <BILLEDQTY>{qty} {unit}</BILLEDQTY>",
            "              </BATCHALLOCATIONS.LIST>",
            "            </ALLINVENTORYENTRIES.LIST>",
        ])

    subtotal = float(order.subtotal)
    gst_total = float(order.gst_amount)
    total = float(order.total_amount)

    xml_lines.extend([
        "            <!-- Ledger Entries -->",
        "            <LEDGERENTRIES.LIST>",
        f"              <LEDGERNAME>{cust_name}</LEDGERNAME>",
        "              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>",
        f"              <AMOUNT>{total:.2f}</AMOUNT>",
        "            </LEDGERENTRIES.LIST>",
        "            <LEDGERENTRIES.LIST>",
        f"              <LEDGERNAME>{'GST Sales Wholesale' if is_intrastate else 'IGST Sales Interstate'}</LEDGERNAME>",
        "              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>",
        f"              <AMOUNT>-{subtotal:.2f}</AMOUNT>",
        "            </LEDGERENTRIES.LIST>",
    ])

    if is_intrastate:
        gst_half = gst_total / 2.0
        xml_lines.extend([
            "            <LEDGERENTRIES.LIST>",
            "              <LEDGERNAME>Output CGST 9%</LEDGERNAME>",
            "              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>",
            f"              <AMOUNT>-{gst_half:.2f}</AMOUNT>",
            "            </LEDGERENTRIES.LIST>",
            "            <LEDGERENTRIES.LIST>",
            "              <LEDGERNAME>Output SGST 9%</LEDGERNAME>",
            "              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>",
            f"              <AMOUNT>-{gst_half:.2f}</AMOUNT>",
            "            </LEDGERENTRIES.LIST>",
        ])
    else:
        xml_lines.extend([
            "            <LEDGERENTRIES.LIST>",
            "              <LEDGERNAME>Output IGST 18%</LEDGERNAME>",
            "              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>",
            f"              <AMOUNT>-{gst_total:.2f}</AMOUNT>",
            "            </LEDGERENTRIES.LIST>",
        ])

    xml_lines.extend([
        "          </VOUCHER>",
        "        </TALLYMESSAGE>",
        "      </REQUESTDATA>",
        "    </IMPORTDATA>",
        "  </BODY>",
        "</ENVELOPE>",
    ])

    return "\n".join(xml_lines)


def enqueue_tally_sync(db: Session, order_id: int, tally_xml: str, distributor_id: int = 1) -> TallyQueue:
    existing = db.query(TallyQueue).filter(TallyQueue.order_id == order_id).first()
    if existing:
        if existing.distributor_id != distributor_id:
            raise ValueError(f"Order {order_id} belongs to another distributor in Tally queue.")
        return existing
    entry = TallyQueue(
        distributor_id=distributor_id,
        order_id=order_id,
        status="PENDING",
        attempts=0,
        tally_xml=tally_xml,
        version=1,
    )
    db.add(entry)
    db.flush()
    return entry


def recover_stale_tally_leases(db: Session, distributor_id: Optional[int] = None) -> int:
    """Reclaim SYNCING entries whose worker lease expired after a crash/restart."""
    now = _utcnow_naive()
    expired = [TallyQueue.status == "SYNCING", TallyQueue.lease_expires_at < now]
    if distributor_id is not None:
        expired.append(TallyQueue.distributor_id == distributor_id)
    # Most polls encounter no expired lease. Avoid taking SQLite's writer lock
    # on those reads, and repeat the predicate on the update for safe races.
    if not db.query(TallyQueue.id).filter(*expired).first():
        return 0
    stmt = (
        update(TallyQueue).where(*expired)
        .values(
            status="PENDING",
            lease_owner=None,
            lease_expires_at=None,
            version=TallyQueue.version + 1,
        )
    )
    res = db.execute(stmt)
    db.commit()
    return int(res.rowcount or 0)


def claim_tally_lease(
    db: Session,
    entry_id: int,
    worker_id: str,
    distributor_id: Optional[int] = None,
    lease_seconds: int = 60,
) -> TallyQueue:
    recover_stale_tally_leases(db, distributor_id=distributor_id)

    q = db.query(TallyQueue).filter(TallyQueue.id == entry_id)
    if distributor_id is not None:
        q = q.filter(TallyQueue.distributor_id == distributor_id)
    entry = q.first()
    if not entry:
        raise ValueError(f"Tally queue item {entry_id} not found.")
    if entry.status == "SYNCED":
        return entry
    if entry.status == "UNKNOWN_NEEDS_RECONCILIATION":
        raise ValueError(
            f"Queue item {entry_id} is in UNKNOWN_NEEDS_RECONCILIATION state; reconcile before retrying."
        )

    now = _utcnow_naive()
    exp = now + timedelta(seconds=lease_seconds)
    cas = db.execute(
        update(TallyQueue)
        .where(
            TallyQueue.id == entry.id,
            TallyQueue.version == entry.version,
            TallyQueue.status.in_(["PENDING", "FAILED"]),
            or_(TallyQueue.lease_owner == None, TallyQueue.lease_expires_at < now),  # noqa: E711
        )
        .values(
            status="SYNCING",
            lease_owner=worker_id,
            lease_expires_at=exp,
            version=TallyQueue.version + 1,
        )
    )
    if cas.rowcount != 1:
        raise TallyLeaseConflictError(f"Tally queue item {entry_id} is already leased by another worker.")
    db.commit()
    db.expire(entry)
    return db.query(TallyQueue).filter(TallyQueue.id == entry.id).first()


def _backoff_seconds(attempts: int) -> int:
    return min(3600, 15 * (2 ** max(0, attempts - 1)))


def process_tally_queue_item(
    db: Session,
    entry_id: int,
    simulate_failure: bool = False,
    distributor_id: Optional[int] = None,
    worker_id: str = "api-worker",
) -> TallyQueue:
    """
    Process one Tally outbox item using lease locking, exponential backoff,
    SSRF-guarded local HTTP XML delivery, or explicit safe simulation.
    """
    entry = claim_tally_lease(db, entry_id, worker_id=worker_id, distributor_id=distributor_id)
    if entry.status == "SYNCED":
        return entry

    db.expunge(entry)
    db.rollback()
    original_version = entry.version
    now = _utcnow_naive()
    entry.attempts += 1

    if settings.TALLY_SIMULATION_MODE or simulate_failure:
        if simulate_failure:
            entry.status = "FAILED"
            entry.last_error = f"SIMULATED_TIMEOUT: Connection refused at {settings.TALLY_ENDPOINT} (Tally Prime offline)"
            entry.next_retry_at = now + timedelta(seconds=_backoff_seconds(entry.attempts))
        else:
            entry.status = "SYNCED"
            entry.last_error = None
            entry.next_retry_at = None
            entry.sync_timestamp = now
            entry.tally_voucher_guid = entry.tally_voucher_guid or f"SIM-{entry.order_id}-{entry.attempts}"
    else:
        endpoint = validate_tally_endpoint(settings.TALLY_ENDPOINT)
        try:
            resp = httpx.post(
                endpoint,
                content=entry.tally_xml.encode("utf-8"),
                headers={"Content-Type": "application/xml"},
                timeout=settings.TALLY_TIMEOUT_SECONDS,
            )
            ok, err_msg, vch_guid = parse_tally_xml_response(resp.text)
            if resp.status_code < 400 and ok:
                entry.status = "SYNCED"
                entry.last_error = None
                entry.next_retry_at = None
                entry.sync_timestamp = now
                entry.tally_voucher_guid = vch_guid
            else:
                entry.status = "FAILED"
                entry.last_error = err_msg or f"HTTP {resp.status_code} from Tally XML endpoint"
                entry.next_retry_at = now + timedelta(seconds=_backoff_seconds(entry.attempts))
        except (httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
            # Ambiguous outcome after transmitting payload -> DO NOT blind retry!
            entry.status = "UNKNOWN_NEEDS_RECONCILIATION"
            entry.last_error = f"AMBIGUOUS_NETWORK_OUTCOME: {type(exc).__name__} — verify voucher in Tally before retry"
            entry.next_retry_at = None
        except httpx.HTTPError as exc:
            entry.status = "FAILED"
            entry.last_error = f"TALLY_CONNECT_ERROR: {type(exc).__name__}"
            entry.next_retry_at = now + timedelta(seconds=_backoff_seconds(entry.attempts))

    if entry.status == "FAILED" and entry.attempts >= settings.TALLY_MAX_RETRY_ATTEMPTS:
        entry.next_retry_at = None
        entry.last_error = f"MAX_RETRIES_EXCEEDED ({entry.attempts}): {entry.last_error or 'Tally unreachable'}"

    finalized = db.execute(
        update(TallyQueue).where(
            TallyQueue.id == entry.id,
            TallyQueue.distributor_id == entry.distributor_id,
            TallyQueue.status == "SYNCING",
            TallyQueue.lease_owner == worker_id,
            TallyQueue.version == original_version,
        ).values(
            status=entry.status, attempts=entry.attempts, last_error=entry.last_error,
            next_retry_at=entry.next_retry_at, sync_timestamp=entry.sync_timestamp,
            tally_voucher_guid=entry.tally_voucher_guid, lease_owner=None, lease_expires_at=None,
            version=original_version + 1,
        )
    )
    if finalized.rowcount != 1:
        db.rollback()
        raise TallyLeaseConflictError(f"Tally queue item {entry_id} no longer has this worker's lease.")

    if entry.status == "SYNCED":
        db.execute(
            update(Order).where(
                Order.id == entry.order_id, Order.distributor_id == entry.distributor_id, Order.status == "CONFIRMED"
            ).values(status="SYNCED")
        )

    db.add(
        AuditLog(
            distributor_id=entry.distributor_id,
            entity_type="TALLY",
            entity_id=entry.id,
            action=f"TALLY_SYNC_{entry.status}",
            details=f"Order {entry.order_id} Tally XML sync outcome: {entry.status} (Attempt #{entry.attempts})",
        )
    )
    db.commit()
    return db.get(TallyQueue, entry_id)


def reconcile_unknown_tally_item(
    db: Session,
    entry_id: int,
    action: str,
    distributor_id: int,
    user_id: int,
    voucher_guid: Optional[str] = None,
) -> TallyQueue:
    entry = (
        db.query(TallyQueue)
        .filter(TallyQueue.id == entry_id, TallyQueue.distributor_id == distributor_id)
        .first()
    )
    if not entry:
        raise ValueError(f"Tally queue item {entry_id} not found.")
    if entry.status != "UNKNOWN_NEEDS_RECONCILIATION":
        raise ValueError(f"Queue item {entry_id} is not in UNKNOWN_NEEDS_RECONCILIATION state.")

    now = _utcnow_naive()
    if action == "MARK_SYNCED_IN_TALLY":
        entry.status = "SYNCED"
        entry.last_error = None
        entry.sync_timestamp = now
        entry.tally_voucher_guid = voucher_guid or f"MANUAL-RECON-{entry.id}"
        order = (
            db.query(Order)
            .filter(Order.id == entry.order_id, Order.distributor_id == distributor_id)
            .first()
        )
        if order and order.status == "CONFIRMED":
            order.status = "SYNCED"
    elif action == "RESET_TO_PENDING":
        entry.status = "PENDING"
        entry.lease_owner = None
        entry.lease_expires_at = None
        entry.next_retry_at = None
    else:
        raise ValueError("Invalid reconciliation action; use MARK_SYNCED_IN_TALLY or RESET_TO_PENDING.")

    entry.version += 1
    db.add(
        AuditLog(
            distributor_id=distributor_id,
            entity_type="TALLY",
            entity_id=entry.id,
            action=f"TALLY_RECONCILE_{action}",
            user_id=user_id,
            details=f"Accountant reconciled queue #{entry.id} ({action})",
        )
    )
    db.commit()
    db.refresh(entry)
    return entry


def run_due_tally_retries(
    db: Session,
    *,
    distributor_id: Optional[int] = None,
    max_items: int = 20,
    max_attempts: Optional[int] = None,
    worker_id: str = "bg-retry-worker",
    allow_simulation: bool = False,
) -> Dict[str, Any]:
    """
    Bounded automatic retry sweep for due PENDING/FAILED TallyQueue items.
    Strictly skips UNKNOWN_NEEDS_RECONCILIATION entries and respects backoff schedules.
    """
    recovered_leases = recover_stale_tally_leases(db, distributor_id=distributor_id)
    if settings.TALLY_SIMULATION_MODE and not allow_simulation:
        return {
            "recovered_leases": recovered_leases,
            "processed": 0,
            "synced": 0,
            "failed": 0,
            "unknown": 0,
            "skipped_conflicts": 0,
            "mode": "simulation_idle",
        }

    now = _utcnow_naive()
    attempt_cap = max_attempts or settings.TALLY_MAX_RETRY_ATTEMPTS
    q = db.query(TallyQueue).filter(
        TallyQueue.status.in_(["PENDING", "FAILED"]),
        TallyQueue.attempts < attempt_cap,
        or_(TallyQueue.next_retry_at == None, TallyQueue.next_retry_at <= now),  # noqa: E711
    )
    if distributor_id is not None:
        q = q.filter(TallyQueue.distributor_id == distributor_id)

    due_entries = q.order_by(TallyQueue.id.asc()).limit(max_items).all()
    due_ids = [(e.id, e.distributor_id) for e in due_entries]

    synced = 0
    failed = 0
    unknown = 0
    conflicts = 0
    for eid, did in due_ids:
        try:
            updated = process_tally_queue_item(
                db,
                eid,
                distributor_id=did,
                worker_id=worker_id,
            )
            if updated.status == "SYNCED":
                synced += 1
            elif updated.status == "UNKNOWN_NEEDS_RECONCILIATION":
                unknown += 1
            else:
                failed += 1
        except TallyLeaseConflictError:
            db.rollback()
            conflicts += 1

    return {
        "recovered_leases": recovered_leases,
        "processed": synced + failed + unknown,
        "synced": synced,
        "failed": failed,
        "unknown": unknown,
        "skipped_conflicts": conflicts,
        "mode": "simulation" if settings.TALLY_SIMULATION_MODE else "live_http",
    }
