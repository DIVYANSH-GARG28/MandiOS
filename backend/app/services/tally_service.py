import random
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Dict, Any, Optional
from xml.sax.saxutils import escape
from sqlalchemy.orm import Session
from app.models.models import TallyQueue, Order, Customer, AuditLog

def generate_tally_sales_order_xml(order: Order, customer: Customer, items: List[Dict[str, Any]]) -> str:
    """
    Constructs compliant Tally XML import envelope for Sales Order voucher.
    Simulation is clearly marked in tags and headers.
    """
    vch_date = order.created_at.strftime("%Y%m%d") if order.created_at else datetime.now(timezone.utc).strftime("%Y%m%d")
    cust_name = escape(customer.name)
    order_num = escape(order.order_number)

    xml_lines = [
        '<ENVELOPE>',
        '  <HEADER>',
        '    <TALLYREQUEST>Import Data</TALLYREQUEST>',
        '    <SIMULATION>TRUE</SIMULATION>',
        '    <COMMENT>MandiFlow OS Simulated Tally Prime XML Sync</COMMENT>',
        '  </HEADER>',
        '  <BODY>',
        '    <IMPORTDATA>',
        '      <REQUESTDESC>',
        '        <REPORTNAME>Vouchers</REPORTNAME>',
        '        <STATICVARIABLES>',
        '          <SVCURRENTCOMPANY>DELHI ELECTRICAL TRADERS</SVCURRENTCOMPANY>',
        '        </STATICVARIABLES>',
        '      </REQUESTDESC>',
        '      <REQUESTDATA>',
        '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
        f'          <VOUCHER VCHTYPE="Sales Order" ACTION="Create" OBJVIEW="Invoice Voucher View">',
        f'            <DATE>{vch_date}</DATE>',
        f'            <VOUCHERTYPENAME>Sales Order</VOUCHERTYPENAME>',
        f'            <VOUCHERNUMBER>{order_num}</VOUCHERNUMBER>',
        f'            <PARTYLEDGERNAME>{cust_name}</PARTYLEDGERNAME>',
        f'            <BASICBUYERNAME>{cust_name}</BASICBUYERNAME>',
        f'            <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>',
        f'            <PLACEOFSUPPLY>{escape(customer.state)}</PLACEOFSUPPLY>',
        f'            <NARRATION>Auto-generated from MandiFlow Voice OS (Order: {order_num})</NARRATION>',
        '            <!-- Inventory Entries -->'
    ]

    for it in items:
        prod_name = escape(f"{it['product'].brand} {it['product'].model_name} ({it['product'].sku})")
        qty = it["quantity"]
        rate = float(it["unit_price"])
        amount = float(it["total_price"])
        unit = it.get("pack_units", "PCS")

        xml_lines.extend([
            '            <ALLINVENTORYENTRIES.LIST>',
            f'              <STOCKITEMNAME>{prod_name}</STOCKITEMNAME>',
            f'              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>',
            f'              <RATE>{rate:.2f}/{unit}</RATE>',
            f'              <AMOUNT>-{amount:.2f}</AMOUNT>',
            f'              <ACTUALQTY>{qty} {unit}</ACTUALQTY>',
            f'              <BILLEDQTY>{qty} {unit}</BILLEDQTY>',
            '              <BATCHALLOCATIONS.LIST>',
            '                <GODOWNNAME>Main Location</GODOWNNAME>',
            f'                <BATCHNAME>Primary</BATCHNAME>',
            f'                <AMOUNT>-{amount:.2f}</AMOUNT>',
            f'                <ACTUALQTY>{qty} {unit}</ACTUALQTY>',
            f'                <BILLEDQTY>{qty} {unit}</BILLEDQTY>',
            '              </BATCHALLOCATIONS.LIST>',
            '            </ALLINVENTORYENTRIES.LIST>'
        ])

    # Add ledger entries (Sales account + GST)
    subtotal = float(order.subtotal)
    gst_half = float(order.gst_amount) / 2.0  # CGST + SGST for intrastate Delhi NCR
    total = float(order.total_amount)

    xml_lines.extend([
        '            <!-- Ledger Entries -->',
        '            <LEDGERENTRIES.LIST>',
        f'              <LEDGERNAME>{cust_name}</LEDGERNAME>',
        '              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>',
        f'              <AMOUNT>{total:.2f}</AMOUNT>',
        '            </LEDGERENTRIES.LIST>',
        '            <LEDGERENTRIES.LIST>',
        '              <LEDGERNAME>GST Sales Wholesale</LEDGERNAME>',
        '              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>',
        f'              <AMOUNT>-{subtotal:.2f}</AMOUNT>',
        '            </LEDGERENTRIES.LIST>',
        '            <LEDGERENTRIES.LIST>',
        '              <LEDGERNAME>Output CGST 9%</LEDGERNAME>',
        '              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>',
        f'              <AMOUNT>-{gst_half:.2f}</AMOUNT>',
        '            </LEDGERENTRIES.LIST>',
        '            <LEDGERENTRIES.LIST>',
        '              <LEDGERNAME>Output SGST 9%</LEDGERNAME>',
        '              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>',
        f'              <AMOUNT>-{gst_half:.2f}</AMOUNT>',
        '            </LEDGERENTRIES.LIST>',
        '          </VOUCHER>',
        '        </TALLYMESSAGE>',
        '      </REQUESTDATA>',
        '    </IMPORTDATA>',
        '  </BODY>',
        '</ENVELOPE>'
    ])

    return "\n".join(xml_lines)

def enqueue_tally_sync(db: Session, order_id: int, tally_xml: str, distributor_id: int = 1) -> TallyQueue:
    entry = TallyQueue(
        distributor_id=distributor_id,
        order_id=order_id,
        status="PENDING",
        attempts=0,
        tally_xml=tally_xml
    )
    db.add(entry)
    db.flush()
    return entry

def process_tally_queue_item(
    db: Session,
    entry_id: int,
    simulate_failure: bool = False,
    distributor_id: Optional[int] = None,
) -> TallyQueue:
    """Simulates sending XML to Tally Prime running locally on port 9000"""
    q = db.query(TallyQueue).filter(TallyQueue.id == entry_id)
    if distributor_id is not None:
        q = q.filter(TallyQueue.distributor_id == distributor_id)
    entry = q.first()
    if not entry:
        raise ValueError(f"Tally queue item {entry_id} not found.")

    entry.attempts += 1
    if simulate_failure:
        entry.status = "FAILED"
        entry.last_error = "SIMULATED_TIMEOUT: Connection refused at http://localhost:9000 (Tally Prime offline)"
    else:
        entry.status = "SYNCED"
        entry.last_error = None
        entry.sync_timestamp = datetime.now(timezone.utc)

        # Update order status if confirmed
        order = db.query(Order).filter(
            Order.id == entry.order_id,
            Order.distributor_id == entry.distributor_id,
        ).first()
        if order and order.status == "CONFIRMED":
            order.status = "SYNCED"

    db.add(AuditLog(
        distributor_id=entry.distributor_id,
        entity_type="TALLY",
        entity_id=entry.id,
        action=f"TALLY_SYNC_{entry.status}",
        details=f"Order {entry.order_id} Tally XML sync outcome: {entry.status} (Attempt #{entry.attempts})"
    ))

    db.commit()
    db.refresh(entry)
    return entry
