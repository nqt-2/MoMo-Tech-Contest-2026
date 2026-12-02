from unittest.mock import patch
from fastapi.testclient import TestClient

from src.main import app
from src.services.ai_agent import SESSION_ARTIFACTS, _build_tools

client = TestClient(app)


def run_checks() -> None:
    fake_products = [
        {"product_id": "P001", "product_name": "Áo Thun Basic", "price": 220000, "stock_quantity": 10},
    ]
    saved_orders: list[dict] = []
    payment_updates: list[tuple[int, int, str]] = []

    def fake_append_order(row: dict) -> None:
        saved_orders.append(dict(row))

    def fake_get_orders() -> list[dict]:
        return [
            {k: v for k, v in o.items() if k != "items_json"} | {"items": []}
            for o in saved_orders
        ]

    def fake_update_payment(row_num: int, paid: int, status: str) -> None:
        payment_updates.append((row_num, paid, status))
        saved_orders[row_num - 2]["paid_amount"] = paid
        saved_orders[row_num - 2]["payment_status"] = status

    with (
        patch("src.routers.orders.get_all_products", return_value=fake_products),
        patch("src.routers.orders.next_order_id", return_value="ORD_20261202_001"),
        patch("src.routers.orders.append_order", side_effect=fake_append_order),
        patch("src.routers.orders.update_product_stocks"),
        patch("src.routers.orders.append_customer_if_new"),
        patch("src.routers.orders.get_all_orders", side_effect=fake_get_orders),
        patch("src.routers.orders.update_order_payment", side_effect=fake_update_payment),
    ):
        # 1. MOMO20 + COD bị từ chối
        res_cod = client.post(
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
        assert res_cod.status_code == 400

        # 2. tao_don_hang với MOMO20 + MoMo khớp 100% giữa đơn hàng, Sheets và VietQR
        _, tao_don_hang = _build_tools("sess_test")
        tool_res = tao_don_hang(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Nguyễn Huệ",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 2}],
            discount_code="momo20",
        )
        assert tool_res["success"] is True
        assert tool_res["subtotal_amount"] == 440000
        assert tool_res["discount_amount"] == 88000
        assert tool_res["total_amount"] == 352000
        assert saved_orders[0]["total_amount"] == 352000
        assert SESSION_ARTIFACTS["sess_test"]["vietqr"].amount == 352000

        # 3. Đối soát chuyển thiếu -> Mismatch, thanh toán đủ -> Paid, sai mã đơn -> 404
        res_short = client.patch("/orders/ORD_20261202_001/payment", json={"paid_amount": 302000})
        assert res_short.status_code == 200 and res_short.json()["payment_status"] == "Mismatch"

        res_paid = client.patch("/orders/ORD_20261202_001/payment", json={"paid_amount": 352000})
        assert res_paid.status_code == 200 and res_paid.json()["payment_status"] == "Paid"
        assert payment_updates == [(2, 302000, "Mismatch"), (2, 352000, "Paid")]

        res_404 = client.patch("/orders/ORD_NOT_EXIST/payment", json={"paid_amount": 10000})
        assert res_404.status_code == 404

        # 4. Broadcast PR mới tự đăng ký mã giảm giá mới
        res_pr = client.post(
            "/promotions/broadcast",
            json={"title": "Sale Tết", "content": "Giảm 10% toàn bộ đơn", "discount_code": "TET10"},
        )
        assert res_pr.status_code == 200
        res_tet = client.post(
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
        assert res_tet.status_code == 201 and res_tet.json()["total_amount"] == 198000

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    run_checks()
