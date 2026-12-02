import json
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.main import app
from src.services.ai_agent import SESSION_ARTIFACTS, _build_tools

client = TestClient(app)

FAKE_PRODUCTS: list[dict] = [
    {"product_id": "P001", "product_name": "Áo Thun Basic", "price": 220000, "stock_quantity": 10},
]

FAKE_CUSTOMERS: dict[str, dict] = {
    "0901111111": {
        "customer_phone": "0901111111",
        "customer_name": "Minh Anh",
        "default_city": "TP.HCM",
        "total_successful_orders": 8,
        "total_cancelled_orders": 0,
        "average_order_value": 450000,
    },
    "0909999999": {
        "customer_phone": "0909999999",
        "customer_name": "Lý Văn Hoàng",
        "default_city": "TP.HCM",
        "total_successful_orders": 0,
        "total_cancelled_orders": 4,
        "average_order_value": 300000,
    },
}


def find_fake_customer(phone: str) -> dict | None:
    return FAKE_CUSTOMERS.get(phone)


def format_orders_for_read(saved_orders: list[dict]) -> list[dict]:
    result: list[dict] = []
    for order in saved_orders:
        copy_row = dict(order)
        raw_items = copy_row.pop("items_json", "[]")
        copy_row["items"] = json.loads(raw_items)
        result.append(copy_row)
    return result


def test_reject_momo_discount_on_cod() -> None:
    response = client.post(
        "/orders",
        json={
            "customer_phone": "0901111111",
            "customer_name": "Minh Anh",
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Nguyễn Huệ",
            "payment_method": "COD",
            "items": [{"product_id": "P001", "qty": 2}],
            "discount_code": "MOMO20",
        },
    )
    assert response.status_code == 400


def test_ai_create_order_with_vietqr(saved_orders: list[dict]) -> None:
    _, tao_don_hang = _build_tools("sess_test")
    tool_result: dict = tao_don_hang(
        customer_phone="0901111111",
        customer_name="Minh Anh",
        delivery_city="TP.HCM",
        delivery_address="123 Nguyễn Huệ",
        payment_method="MoMo",
        items=[{"product_id": "P001", "qty": 2}],
        discount_code="momo20",
    )
    assert tool_result["success"] is True
    assert tool_result["subtotal_amount"] == 440000
    assert tool_result["discount_amount"] == 88000
    assert tool_result["total_amount"] == 352000
    assert saved_orders[0]["total_amount"] == 352000
    assert SESSION_ARTIFACTS["sess_test"]["vietqr"].amount == 352000


def test_payment_reconciliation(payment_updates: list[tuple[int, int, str]]) -> None:
    res_short = client.patch("/orders/ORD_20261202_001/payment", json={"paid_amount": 302000})
    assert res_short.status_code == 200
    assert res_short.json()["payment_status"] == "Mismatch"

    res_paid = client.patch("/orders/ORD_20261202_001/payment", json={"paid_amount": 352000})
    assert res_paid.status_code == 200
    assert res_paid.json()["payment_status"] == "Paid"
    assert payment_updates == [(2, 302000, "Mismatch"), (2, 352000, "Paid")]

    res_not_found = client.patch("/orders/ORD_NOT_EXIST/payment", json={"paid_amount": 10000})
    assert res_not_found.status_code == 404


def test_broadcast_promo_registers_discount() -> None:
    res_promo = client.post(
        "/promotions/broadcast",
        json={"title": "Sale Tết", "content": "Giảm 10% toàn bộ đơn", "discount_code": "TET10"},
    )
    assert res_promo.status_code == 200

    res_order = client.post(
        "/orders",
        json={
            "customer_phone": "0901111111",
            "customer_name": "Minh Anh",
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Nguyễn Huệ",
            "payment_method": "COD",
            "items": [{"product_id": "P001", "qty": 1}],
            "discount_code": "TET10",
        },
    )
    assert res_order.status_code == 201
    assert res_order.json()["total_amount"] == 198000


def test_ml_risk_scoring(saved_orders: list[dict]) -> None:
    assert saved_orders[0]["risk_score"] == "Green"

    res_risky = client.post(
        "/orders",
        json={
            "customer_phone": "0909999999",
            "customer_name": "Lý Văn Hoàng",
            "delivery_city": "Hà Nội",
            "delivery_address": "95 Giải Phóng",
            "payment_method": "COD",
            "items": [{"product_id": "P001", "qty": 6}],
        },
    )
    assert res_risky.status_code == 201
    assert res_risky.json()["risk_score"] == "Red"
    assert saved_orders[-1]["risk_score"] == "Red"


def test_dashboard_summary_and_status(stock_updates: list[list[tuple[int, int]]]) -> None:
    res_summary = client.get("/dashboard/summary")
    assert res_summary.status_code == 200
    data: dict = res_summary.json()
    assert data["kpis"]["total_orders"] == 3
    assert data["kpis"]["paid_revenue"] == 352000
    assert data["kpis"]["red_alert_count"] == 1
    assert data["orders"][0]["customer_name"] == "Lý Văn Hoàng"
    assert data["charts"]["risk_counts"]["Red"] == 1

    res_cancel = client.patch("/orders/ORD_20261202_003/status", json={"order_status": "Cancelled"})
    assert res_cancel.status_code == 200
    assert res_cancel.json()["order_status"] == "Cancelled"
    assert stock_updates[-1] == [(2, 16)]


def run_checks() -> None:
    saved_orders: list[dict] = []
    payment_updates: list[tuple[int, int, str]] = []
    stock_updates: list[list[tuple[int, int]]] = []

    def fake_next_order_id(date_str: str) -> str:
        return f"ORD_20261202_{len(saved_orders) + 1:03d}"

    def fake_append_order(row: dict) -> None:
        saved_orders.append(dict(row))

    def fake_get_orders() -> list[dict]:
        return format_orders_for_read(saved_orders)

    def fake_update_payment(row_num: int, paid: int, status: str) -> None:
        payment_updates.append((row_num, paid, status))
        saved_orders[row_num - 2]["paid_amount"] = paid
        saved_orders[row_num - 2]["payment_status"] = status

    def fake_update_status(row_num: int, status: str) -> None:
        saved_orders[row_num - 2]["order_status"] = status

    def fake_update_stocks(updates: list[tuple[int, int]]) -> None:
        stock_updates.append(updates)

    def fake_get_customers() -> list[dict]:
        return list(FAKE_CUSTOMERS.values())

    with (
        patch("src.routers.orders.get_all_products", return_value=FAKE_PRODUCTS),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", side_effect=fake_next_order_id),
        patch("src.routers.orders.append_order", side_effect=fake_append_order),
        patch("src.routers.orders.update_product_stocks", side_effect=fake_update_stocks),
        patch("src.routers.orders.append_customer_if_new"),
        patch("src.routers.orders.get_all_orders", side_effect=fake_get_orders),
        patch("src.routers.orders.update_order_payment", side_effect=fake_update_payment),
        patch("src.routers.orders.update_order_status", side_effect=fake_update_status),
        patch("src.routers.dashboard.get_all_orders", side_effect=fake_get_orders),
        patch("src.routers.dashboard.get_all_products", return_value=FAKE_PRODUCTS),
        patch("src.routers.dashboard.get_all_customers", side_effect=fake_get_customers),
    ):
        test_reject_momo_discount_on_cod()
        test_ai_create_order_with_vietqr(saved_orders)
        test_payment_reconciliation(payment_updates)
        test_broadcast_promo_registers_discount()
        test_ml_risk_scoring(saved_orders)
        test_dashboard_summary_and_status(stock_updates)

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    run_checks()
