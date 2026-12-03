from fastapi import APIRouter, Depends, HTTPException
import gspread

from src.db.sheets import get_all_customers, get_all_orders, get_all_products, safe_int
from src.routers.auth import require_admin

router = APIRouter(tags=["Dashboard B2B"])


def attach_customer_names(orders: list[dict], customers: list[dict]) -> list[dict]:
    phone_to_name: dict[str, str] = {}
    for customer in customers:
        phone = str(customer["customer_phone"])
        phone_to_name[phone] = str(customer["customer_name"]).strip()

    enriched_orders: list[dict] = []
    for order in reversed(orders):
        row = dict(order)
        phone = str(row["customer_phone"])
        registered_name = phone_to_name.get(phone, "")
        raw_recipient = str(row.get("recipient_name", "")).strip()
        row["customer_name"] = registered_name or raw_recipient or "Khách mới"
        row["recipient_name"] = raw_recipient or row["customer_name"]
        enriched_orders.append(row)
    return enriched_orders


def build_mismatch_orders(orders: list[dict]) -> list[dict]:
    mismatches: list[dict] = []
    for order in orders:
        if order["payment_status"] == "Mismatch" and order["order_status"] != "Cancelled":
            row = dict(order)
            total_amt = safe_int(row.get("total_amount"))
            paid_amt = safe_int(row.get("paid_amount"))
            row["shortfall"] = max(0, total_amt - paid_amt)
            row["overpaid"] = max(0, paid_amt - total_amt)
            mismatches.append(row)
    return mismatches


def build_kpis(orders: list[dict], products: list[dict], mismatch_orders: list[dict]) -> dict:
    paid_revenue = 0
    pending_amount = 0
    red_alert_count = 0

    for order in orders:
        total_amt = safe_int(order.get("total_amount"))
        is_cancelled = order["order_status"] == "Cancelled"

        if order["payment_status"] == "Paid" and not is_cancelled:
            paid_revenue += safe_int(order.get("paid_amount"))
        elif order["payment_status"] == "Pending" and not is_cancelled:
            pending_amount += total_amt

        if order["risk_score"] == "Red" and order["order_status"] == "Pending":
            red_alert_count += 1

    mismatch_shortfall = 0
    for item in mismatch_orders:
        mismatch_shortfall += safe_int(item.get("shortfall"))

    low_stock_count = 0
    for product in products:
        if safe_int(product.get("stock_quantity")) <= 2:
            low_stock_count += 1

    return {
        "total_orders": len(orders),
        "paid_revenue": paid_revenue,
        "pending_amount": pending_amount,
        "mismatch_count": len(mismatch_orders),
        "mismatch_shortfall": mismatch_shortfall,
        "red_alert_count": red_alert_count,
        "low_stock_count": low_stock_count,
    }


def build_charts(orders: list[dict]) -> dict:
    daily_totals: dict[str, dict[str, int]] = {}
    risk_counts: dict[str, int] = {"Green": 0, "Yellow": 0, "Red": 0}

    for order in orders:
        risk = str(order["risk_score"])
        if risk in risk_counts:
            risk_counts[risk] += 1

        if order["order_status"] == "Cancelled":
            continue

        date_str = str(order["timestamp"])[:10]
        if date_str not in daily_totals:
            daily_totals[date_str] = {"revenue": 0, "order_count": 0}
        if order["payment_status"] == "Paid":
            daily_totals[date_str]["revenue"] += safe_int(order.get("paid_amount"))
        daily_totals[date_str]["order_count"] += 1

    revenue_by_date: list[dict] = []
    for date_str in sorted(daily_totals.keys()):
        revenue_by_date.append({
            "date": date_str,
            "revenue": daily_totals[date_str]["revenue"],
            "order_count": daily_totals[date_str]["order_count"],
        })

    return {
        "revenue_by_date": revenue_by_date,
        "risk_counts": risk_counts,
    }


@router.get("/dashboard/summary", dependencies=[Depends(require_admin)])
def get_dashboard_summary() -> dict:
    try:
        orders = get_all_orders()
        products = get_all_products()
        customers = get_all_customers()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read dashboard data from Google Sheets") from exc

    enriched_orders = attach_customer_names(orders, customers)
    mismatch_orders = build_mismatch_orders(enriched_orders)
    kpis = build_kpis(enriched_orders, products, mismatch_orders)
    charts = build_charts(enriched_orders)

    return {
        "kpis": kpis,
        "charts": charts,
        "mismatch_orders": mismatch_orders,
        "orders": enriched_orders,
        "products": products,
        "customers": customers,
    }
