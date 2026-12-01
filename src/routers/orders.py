from datetime import datetime
import json
from fastapi import APIRouter, HTTPException
import gspread

from src.db.sheets import (
    append_customer_if_new,
    append_order,
    get_all_orders,
    get_all_products,
    next_order_id,
    update_product_stocks,
)
from src.schemas import OrderCreate

router = APIRouter(tags=["Orders"])


@router.get("/orders")
def get_orders() -> list[dict]:
    return get_all_orders()


@router.post("/orders", status_code=201)
def create_order(order: OrderCreate) -> dict:
    merged_qty: dict[str, int] = {}
    for item in order.items:
        merged_qty[item.product_id] = merged_qty.get(item.product_id, 0) + item.qty

    try:
        products = get_all_products()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read products from Google Sheets") from exc

    catalog = {p["product_id"]: (row_num, p) for row_num, p in enumerate(products, start=2)}

    order_items = []
    stock_updates: list[tuple[int, int]] = []
    total_quantity = 0
    total_amount = 0

    for product_id, qty in merged_qty.items():
        if product_id not in catalog:
            raise HTTPException(status_code=404, detail=f"Product not found: {product_id}")

        row_num, product = catalog[product_id]
        stock = int(product["stock_quantity"])
        if qty > stock:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough stock for {product_id} ({product['product_name']}): requested {qty}, available {stock}",
            )

        price = int(product["price"])
        order_items.append({
            "id": product_id,
            "name": product["product_name"],
            "qty": qty,
            "price": price,
        })
        stock_updates.append((row_num, stock - qty))
        total_quantity += qty
        total_amount += price * qty

    now = datetime.now()
    # shortcut: hardcode Green until Phase 2 ML fraud model is wired in
    risk_score = "Green"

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
            "payment_status": "Pending",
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
        "total_amount": total_amount,
        "payment_method": order.payment_method,
        "payment_status": "Pending",
        "order_status": "Pending",
        "risk_score": risk_score,
    }
