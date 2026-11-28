from decimal import Decimal
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.orm import Session
from app.models.models import Customer, Product, Warehouse, Inventory

class ValidationService:
    def __init__(self, db: Session, distributor_id: int = 1):
        self.db = db
        self.distributor_id = distributor_id

    def check_stock(
        self,
        product_id: int,
        requested_qty: int,
        warehouse_id: int
    ) -> Dict[str, Any]:
        """
        Calculates available stock using:
        Available Stock = On-Hand − Reserved − Damaged − Blocked
        Checks other warehouses within the same distributor if insufficient.
        """
        inv = self.db.query(Inventory).filter(
            Inventory.distributor_id == self.distributor_id,
            Inventory.product_id == product_id,
            Inventory.warehouse_id == warehouse_id
        ).first()

        product = self.db.query(Product).filter(
            Product.id == product_id,
            Product.distributor_id == self.distributor_id,
        ).first()
        sku = product.sku if product else f"PROD-{product_id}"

        on_hand = inv.on_hand if inv else 0
        reserved = inv.reserved if inv else 0
        damaged = inv.damaged if inv else 0
        blocked = inv.blocked if inv else 0

        avail = max(0, on_hand - reserved - damaged - blocked)
        is_sufficient = avail >= requested_qty

        alternative_warehouses = []
        if not is_sufficient:
            other_inventories = self.db.query(Inventory).filter(
                Inventory.distributor_id == self.distributor_id,
                Inventory.product_id == product_id,
                Inventory.warehouse_id != warehouse_id
            ).all()

            for other_inv in other_inventories:
                other_avail = other_inv.available_stock
                if other_avail > 0:
                    alternative_warehouses.append({
                        "warehouse_id": other_inv.warehouse_id,
                        "warehouse_name": other_inv.warehouse.name,
                        "warehouse_code": other_inv.warehouse.code,
                        "available_stock": other_avail
                    })

        return {
            "product_id": product_id,
            "sku": sku,
            "requested_qty": requested_qty,
            "available_stock": avail,
            "on_hand": on_hand,
            "reserved": reserved,
            "damaged": damaged,
            "blocked": blocked,
            "is_sufficient": is_sufficient,
            "alternative_warehouses": alternative_warehouses
        }

    def check_credit(
        self,
        customer_id: int,
        order_amount: Decimal
    ) -> Dict[str, Any]:
        """
        Checks credit limit against current outstanding + order amount.
        Triggers approval request if breached.
        """
        customer = self.db.query(Customer).filter(
            Customer.id == customer_id,
            Customer.distributor_id == self.distributor_id,
        ).first()
        if not customer:
            return {
                "customer_id": customer_id,
                "credit_limit": Decimal("0.00"),
                "outstanding_balance": Decimal("0.00"),
                "order_amount": order_amount,
                "projected_balance": order_amount,
                "breach_amount": order_amount,
                "is_breached": True,
                "requires_approval": True,
                "message": "Customer not found"
            }

        limit = customer.credit_limit
        outstanding = customer.outstanding_balance
        projected = outstanding + order_amount
        is_breached = projected > limit
        breach_amount = max(Decimal("0.00"), projected - limit)

        message = ""
        if is_breached:
            message = (
                f"Credit limit breach: ₹{outstanding:,.2f} outstanding plus ₹{order_amount:,.2f} "
                f"against a ₹{limit:,.2f} limit requires authenticated owner approval."
            )
        else:
            message = (
                f"Credit verified. Current outstanding ₹{outstanding:,.2f}, "
                f"remaining limit ₹{(limit - projected):,.2f}."
            )

        return {
            "customer_id": customer.id,
            "customer_name": customer.name,
            "credit_limit": limit,
            "outstanding_balance": outstanding,
            "order_amount": order_amount,
            "projected_balance": projected,
            "breach_amount": breach_amount,
            "is_breached": is_breached,
            "requires_approval": is_breached,
            "message": message
        }

    def validate_full_draft(
        self,
        customer_id: int,
        warehouse_id: int,
        items: List[Dict[str, Any]]
    ) -> Tuple[bool, List[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """
        Executes end-to-end validation for draft order.
        Returns: (all_valid, messages, stock_status, credit_status)
        """
        messages = []
        all_valid = True

        total_order_amount = Decimal("0.00")
        stock_status = None

        for item in items:
            product_id = item.get("product_id")
            qty = item.get("quantity", 0)
            unit_price = Decimal(str(item.get("unit_price", 0)))
            total_item_price = unit_price * qty
            total_order_amount += total_item_price

            stock_res = self.check_stock(product_id, qty, warehouse_id)
            stock_status = stock_res

            if not stock_res["is_sufficient"]:
                all_valid = False
                avail = stock_res["available_stock"]
                alts = stock_res["alternative_warehouses"]
                if alts:
                    alt_desc = ", ".join([f"{a['warehouse_name']} ({a['available_stock']} pcs)" for a in alts])
                    messages.append(
                        f"{avail} pieces available hain. Partial order ya doosra godown ({alt_desc})?"
                    )
                else:
                    messages.append(
                        f"Stock insufficient: keval {avail} pieces available hain {qty} pieces ke liye."
                    )
            else:
                messages.append(f"{qty} pieces available hain.")

        credit_res = self.check_credit(customer_id, total_order_amount)
        if credit_res["is_breached"]:
            all_valid = False
            messages.append(credit_res["message"])
        else:
            messages.append("Credit verified hai.")

        return all_valid, messages, stock_status, credit_res
