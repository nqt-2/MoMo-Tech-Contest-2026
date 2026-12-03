from datetime import datetime
import json
import re
import threading
from fastapi import APIRouter, HTTPException
import gspread

from src.db.sheets import (
    append_customer_if_new,
    append_order,
    find_customer,
    get_all_orders,
    get_all_products,
    next_order_id,
    safe_int,
    update_customer_stats,
    update_order_payment,
    update_order_status,
    update_product_stocks,
)
from src.schemas import OrderCreate, PaymentUpdate, StatusUpdate
from src.services.risk_model import predict_risks
router = APIRouter(tags=["Orders"])

# shortcut: in-memory promo registry seeded with MOMO20, move to Sheets if running multiple workers
DISCOUNT_CODES: dict[str, tuple[int, str | None]] = {"MOMO20": (20, "MoMo")}
# shortcut: process-level lock serializes Sheets writes, use distributed lock if running multiple workers
ORDER_LOCK = threading.Lock()


def register_promo_discount(code: str | None, content: str) -> None:
    if not code or not code.strip():
        return
    normalized_code = code.strip().upper()
    lowered = content.lower()

    # Ưu tiên bắt số % đi sau từ khóa giảm giá để tránh nhầm với "100% cotton"
    match = re.search(r"(?:giảm|ưu đãi|sale|voucher|mã|off)[^\d%]{0,20}(\d+)\s*%", lowered)
    if not match:
        match = re.search(r"(\d+)\s*%", lowered)

    if not match:
        if normalized_code in DISCOUNT_CODES:
            return
        percent = 0
    else:
        percent = min(int(match.group(1)), 99)

    is_momo_only = bool(re.search(r"(?:thanh toán|qua|ví)\s*(?:vietqr\s*)?momo|vietqr", lowered))
    required_method = "MoMo" if is_momo_only else None
    DISCOUNT_CODES[normalized_code] = (percent, required_method)


@router.get("/orders")
def get_orders() -> list[dict]:
    try:
        return get_all_orders()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read orders from Google Sheets") from exc


@router.post("/orders", status_code=201)
def create_order(order: OrderCreate) -> dict:
    merged_qty: dict[str, int] = {}
    for item in order.items:
        merged_qty[item.product_id] = merged_qty.get(item.product_id, 0) + item.qty

    with ORDER_LOCK:
        try:
            products = get_all_products()
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to read products from Google Sheets") from exc

        catalog = {p["product_id"]: (p.get("_row_num", idx), p) for idx, p in enumerate(products, start=2)}

        order_items = []
        stock_updates: list[tuple[int, int]] = []
        total_quantity = 0
        subtotal_amount = 0

        for product_id, qty in merged_qty.items():
            if product_id not in catalog:
                raise HTTPException(status_code=404, detail=f"Product not found: {product_id}")

            row_num, product = catalog[product_id]
            stock = safe_int(product.get("stock_quantity"))
            if qty > stock:
                raise HTTPException(
                    status_code=400,
                    detail=f"Not enough stock for {product_id} ({product['product_name']}): requested {qty}, available {stock}",
                )

            price = safe_int(product.get("price"))
            order_items.append({
                "id": product_id,
                "name": product["product_name"],
                "qty": qty,
                "price": price,
            })
            stock_updates.append((row_num, stock - qty))
            total_quantity += qty
            subtotal_amount += price * qty

        discount_code = (order.discount_code or "").strip().upper() or None
        discount_amount = 0
        if discount_code:
            if discount_code not in DISCOUNT_CODES:
                raise HTTPException(status_code=400, detail=f"Invalid discount code: {discount_code}")
            percent, required_method = DISCOUNT_CODES[discount_code]
            if required_method and order.payment_method != required_method:
                raise HTTPException(
                    status_code=400,
                    detail=f"Discount code {discount_code} is only valid for {required_method} payment",
                )
            discount_amount = round(subtotal_amount * percent / 100)

        total_amount = subtotal_amount - discount_amount
        initial_payment_status = "Paid" if total_amount == 0 else "Pending"

        now = datetime.now()
        try:
            customer = find_customer(order.customer_phone)
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to read customers from Google Sheets") from exc
        risk_score, risk_probability = predict_risks(
            payment_method=order.payment_method,
            delivery_city=order.delivery_city,
            total_amount=total_amount,
            total_quantity=total_quantity,
            customer=customer,
            order_time=now
        )

        try:
            order_id = next_order_id(now.strftime("%Y%m%d"))
            order_row = {
                "order_id": order_id,
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
                "customer_phone": order.customer_phone,
                "items_json": json.dumps(order_items, ensure_ascii=False),
                "delivery_city": order.delivery_city,
                "delivery_address": order.delivery_address,
                "total_quantity": total_quantity,
                "total_amount": total_amount,
                "paid_amount": 0,
                "payment_method": order.payment_method,
                "payment_status": initial_payment_status,
                "order_status": "Pending",
                "risk_score": risk_score,
            }
            append_order(order_row)
            update_product_stocks(stock_updates)
            append_customer_if_new(order.customer_phone, order.customer_name, order.delivery_city)
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to save order to Google Sheets") from exc

    return {
        "order_id": order_id,
        "timestamp": order_row["timestamp"],
        "customer_phone": order.customer_phone,
        "customer_name": order.customer_name,
        "delivery_city": order.delivery_city,
        "delivery_address": order.delivery_address,
        "items": order_items,
        "total_quantity": total_quantity,
        "subtotal_amount": subtotal_amount,
        "discount_code": discount_code,
        "discount_amount": discount_amount,
        "total_amount": total_amount,
        "payment_method": order.payment_method,
        "payment_status": initial_payment_status,
        "order_status": "Pending",
        "risk_score": risk_score,
        "risk_probability": risk_probability,
    }


@router.patch("/orders/{order_id}/payment")
def update_payment(order_id: str, payload: PaymentUpdate) -> dict:
    with ORDER_LOCK:
        try:
            orders = get_all_orders()
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to read orders from Google Sheets") from exc

        target_row = None
        target_order = None
        for idx, order in enumerate(orders, start=2):
            if order["order_id"] == order_id:
                target_row = order.get("_row_num", idx)
                target_order = order
                break

        if target_order is None or target_row is None:
            raise HTTPException(status_code=404, detail=f"Order not found: {order_id}")

        if target_order["order_status"] == "Cancelled":
            raise HTTPException(status_code=400, detail="Cannot update payment for a cancelled order")
        if target_order["payment_status"] == "Paid":
            raise HTTPException(status_code=400, detail="Order is already paid")

        total_amount = safe_int(target_order.get("total_amount"))
        if payload.paid_amount == 0:
            payment_status = "Pending"
        elif payload.paid_amount == total_amount:
            payment_status = "Paid"
        else:
            payment_status = "Mismatch"

        try:
            update_order_payment(target_row, payload.paid_amount, payment_status)
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to update payment in Google Sheets") from exc

        target_order["paid_amount"] = payload.paid_amount
        target_order["payment_status"] = payment_status
        return target_order

@router.patch("/orders/{order_id}/status")
def update_status(order_id: str, status: StatusUpdate) -> dict:
    with ORDER_LOCK:
        try:
            orders = get_all_orders()
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to read orders from Google Sheets") from exc

        target_row = None
        target_order = None
        for idx, order in enumerate(orders, start=2):
            if order["order_id"] == order_id:
                target_row = order.get("_row_num", idx)
                target_order = order
                break

        if target_order is None or target_row is None:
            raise HTTPException(status_code=404, detail=f"Order not found: {order_id}")

        current_status = target_order["order_status"]
        if current_status == "Cancelled" and status.order_status != "Cancelled":
            raise HTTPException(status_code=400, detail="Cannot reopen a cancelled order")

        stock_updates: list[tuple[int, int]] = []
        if current_status != "Cancelled" and status.order_status == "Cancelled":
            try:
                products = get_all_products()
            except (gspread.exceptions.GSpreadException, OSError) as exc:
                raise HTTPException(status_code=503, detail="Failed to read products from Google Sheets") from exc

            catalog = {p["product_id"]: (p.get("_row_num", idx), p) for idx, p in enumerate(products, start=2)}
            for item in target_order["items"]:
                product_id = item["id"]
                if product_id in catalog:
                    row_num, product = catalog[product_id]
                    new_stock = safe_int(product.get("stock_quantity")) + safe_int(item.get("qty"))
                    stock_updates.append((row_num, new_stock))

        total_amount = safe_int(target_order.get("total_amount"))
        try:
            update_order_status(target_row, status.order_status)

            # Đơn COD giao hoàn tất -> tự động ghi nhận đã thu hộ đủ tiền
            if status.order_status == "Completed" and target_order["payment_method"] == "COD":
                update_order_payment(target_row, total_amount, "Paid")
                target_order["paid_amount"] = total_amount
                target_order["payment_status"] = "Paid"

            if stock_updates:
                update_product_stocks(stock_updates)

            # Cập nhật lịch sử mua/hủy của khách để ML chấm điểm rủi ro chính xác ở các đơn sau
            if current_status != status.order_status and status.order_status in ("Completed", "Cancelled"):
                phone = str(target_order["customer_phone"])
                customer = find_customer(phone)
                if customer is not None:
                    success = safe_int(customer.get("total_successful_orders"))
                    cancelled = safe_int(customer.get("total_cancelled_orders"))
                    old_total = safe_int(customer.get("average_order_value")) * (success + cancelled)

                    if current_status == "Completed":
                        success = max(0, success - 1)
                    if status.order_status == "Completed":
                        success += 1
                    else:
                        cancelled += 1

                    new_total = old_total if current_status == "Completed" else old_total + total_amount
                    aov = round(new_total / (success + cancelled))
                    update_customer_stats(phone, success, cancelled, aov)
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Failed to update order status in Google Sheets") from exc

        target_order["order_status"] = status.order_status
        return target_order