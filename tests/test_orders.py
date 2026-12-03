from concurrent.futures import ThreadPoolExecutor
import json
import time
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.config import ADMIN_PASSWORD, ADMIN_USERNAME, DEFAULT_DEMO_PASSWORD
from src.main import app
from src.routers.auth import create_access_token
from src.services.ai_agent import SESSION_ARTIFACTS, SESSION_PHONES, _build_tools

ADMIN_TOKEN = create_access_token(sub=ADMIN_USERNAME, role="admin", name="Quản trị viên")
VIP_TOKEN = create_access_token(sub="0901111111", role="customer", name="Minh Anh", city="TP.HCM")
OTHER_TOKEN = create_access_token(sub="0381234567", role="customer", name="Khánh Linh", city="TP.HCM")

ADMIN_HEADERS = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
VIP_HEADERS = {"Authorization": f"Bearer {VIP_TOKEN}"}
OTHER_HEADERS = {"Authorization": f"Bearer {OTHER_TOKEN}"}

client = TestClient(app, headers=ADMIN_HEADERS)
anon_client = TestClient(app)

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
    # Mặc định ban đầu không có khuyến mãi nào, kể cả MOMO20 trên MoMo
    assert client.get("/promotions/latest").json() is None
    res_no_promo = client.post(
        "/orders",
        json={
            "customer_phone": "0901111111",
            "customer_name": "Minh Anh",
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Nguyễn Huệ",
            "payment_method": "MoMo",
            "items": [{"product_id": "P001", "qty": 1}],
            "discount_code": "MOMO20",
        },
    )
    assert res_no_promo.status_code == 400

    # Quản lý phát PR kích hoạt mã MOMO20 (mặc định 60 phút)
    res_broadcast = client.post(
        "/promotions/broadcast",
        json={
            "title": "Flash Sale Tri Ân Khách MoMo",
            "content": "Giảm 20% cho đơn hàng đặt hôm nay và thanh toán qua VietQR MoMo.",
            "discount_code": "MOMO20",
        },
    )
    assert res_broadcast.status_code == 200
    assert res_broadcast.json()["expires_at"] is not None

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
    _, kiem_tra_ma_giam_gia, tao_don_hang, _ = _build_tools("sess_test")
    check_bad = kiem_tra_ma_giam_gia("KHONGTONTAI")
    assert check_bad["valid"] is False

    check_ok = kiem_tra_ma_giam_gia("momo20")
    assert check_ok["valid"] is True
    assert check_ok["percent"] == 20
    assert check_ok["required_method"] == "MoMo"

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

    # Bug 3: Không bắt nhầm "100% Cotton" thành giảm 99%, và không khóa COD vì chữ "MoMo" ở tên shop
    res_cotton = client.post(
        "/promotions/broadcast",
        json={
            "title": "Ưu đãi MoMo Demo Shop - Áo 100% Cotton",
            "content": "Áo 100% cotton giảm 15% cho mọi đơn hàng tại MoMo Demo Shop",
            "discount_code": "COTTON15",
        },
    )
    assert res_cotton.status_code == 200

    res_cod_cotton = client.post(
        "/orders",
        json={
            "customer_phone": "0901111111",
            "customer_name": "Minh Anh",
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Nguyễn Huệ",
            "payment_method": "COD",
            "items": [{"product_id": "P001", "qty": 1}],
            "discount_code": "COTTON15",
        },
    )
    assert res_cod_cotton.status_code == 201
    assert res_cod_cotton.json()["discount_amount"] == 33000
    assert res_cod_cotton.json()["total_amount"] == 187000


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
    assert data["kpis"]["total_orders"] == 4
    assert data["kpis"]["paid_revenue"] == 352000
    assert data["kpis"]["red_alert_count"] == 1
    assert data["orders"][0]["customer_name"] == "Lý Văn Hoàng"
    assert data["charts"]["risk_counts"]["Red"] == 1

    # Bug 1 & Bug 2: Đơn COD hoàn tất -> tự động tính Paid vào doanh thu & tăng đơn thành công của khách
    before_success = FAKE_CUSTOMERS["0901111111"]["total_successful_orders"]
    res_complete_cod = client.patch("/orders/ORD_20261202_002/status", json={"order_status": "Completed"})
    assert res_complete_cod.status_code == 200
    assert res_complete_cod.json()["payment_status"] == "Paid"
    assert res_complete_cod.json()["paid_amount"] == 198000
    assert FAKE_CUSTOMERS["0901111111"]["total_successful_orders"] == before_success + 1

    # Bug 2: Đơn bị hủy -> hoàn kho & tăng số đơn hủy của khách
    before_cancel = FAKE_CUSTOMERS["0909999999"]["total_cancelled_orders"]
    res_cancel = client.patch("/orders/ORD_20261202_004/status", json={"order_status": "Cancelled"})
    assert res_cancel.status_code == 200
    assert res_cancel.json()["order_status"] == "Cancelled"
    assert stock_updates[-1] == [(2, 16)]
    assert FAKE_CUSTOMERS["0909999999"]["total_cancelled_orders"] == before_cancel + 1

    res_after = client.get("/dashboard/summary").json()
    assert res_after["kpis"]["paid_revenue"] == 352000 + 198000


def test_concurrent_orders_no_oversell() -> None:
    # Bug 5: 2 khách bấm đặt cùng lúc món chỉ còn tồn kho = 1 -> chỉ 1 đơn được phép thành công
    limited_products = [{"product_id": "P001", "product_name": "Áo Giới Hạn", "price": 220000, "stock_quantity": 1}]
    concurrent_orders: list[dict] = []

    def slow_next_id(date_str: str) -> str:
        time.sleep(0.04)
        return f"ORD_{date_str}_{len(concurrent_orders) + 1:03d}"

    def append_concurrent(row: dict) -> None:
        concurrent_orders.append(dict(row))

    def update_limited_stock(updates: list[tuple[int, int]]) -> None:
        for _, new_stock in updates:
            limited_products[0]["stock_quantity"] = new_stock

    payload = {
        "customer_phone": "0901111111",
        "customer_name": "Minh Anh",
        "delivery_city": "TP.HCM",
        "delivery_address": "123 Nguyễn Huệ",
        "payment_method": "COD",
        "items": [{"product_id": "P001", "qty": 1}],
    }

    with (
        patch("src.routers.orders.get_all_products", side_effect=lambda: [dict(limited_products[0])]),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", side_effect=slow_next_id),
        patch("src.routers.orders.append_order", side_effect=append_concurrent),
        patch("src.routers.orders.update_product_stocks", side_effect=update_limited_stock),
        patch("src.routers.orders.append_customer_if_new"),
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(client.post, "/orders", json=payload)
            f2 = pool.submit(client.post, "/orders", json=payload)
            statuses = sorted([f1.result().status_code, f2.result().status_code])

    assert statuses == [201, 400]
    assert len(concurrent_orders) == 1
    assert limited_products[0]["stock_quantity"] == 0


def test_zero_amount_momo_and_no_duplicate_tool_order() -> None:
    # Bug 6: Đơn MoMo 0đ không văng lỗi VietQR & gọi tao_don_hang 2 lần trong 1 lượt không tạo trùng đơn
    free_products = [{"product_id": "P001", "product_name": "Quà Tặng 0đ", "price": 0, "stock_quantity": 5}]
    tool_orders: list[dict] = []

    with (
        patch("src.routers.orders.get_all_products", return_value=free_products),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", side_effect=lambda d: f"ORD_{d}_{len(tool_orders) + 1:03d}"),
        patch("src.routers.orders.append_order", side_effect=lambda r: tool_orders.append(dict(r))),
        patch("src.routers.orders.update_product_stocks"),
        patch("src.routers.orders.append_customer_if_new"),
    ):
        SESSION_ARTIFACTS["sess_bug6"] = {"order_summary": None, "vietqr": None}
        _, _, tao_don_hang, _ = _build_tools("sess_bug6")

        first = tao_don_hang(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Nguyễn Huệ",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 1}],
        )
        second = tao_don_hang(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Nguyễn Huệ",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 1}],
        )

    assert first["success"] is True
    assert first["has_vietqr"] is False
    assert SESSION_ARTIFACTS["sess_bug6"]["order_summary"]["payment_status"] == "Paid"
    assert second["order_id"] == first["order_id"]
    assert len(tool_orders) == 1


def test_bugs_7_8_9_10() -> None:
    from datetime import datetime
    from src.services.risk_model import extract_features

    # Bug 7: Đơn đã Paid hoặc đã Cancelled không được bị sửa ngược về Mismatch
    locked_orders = [
        {
            "order_id": "ORD_PAID",
            "timestamp": "2026-12-03 10:00:00",
            "customer_phone": "0901111111",
            "items": [],
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Q1",
            "total_quantity": 1,
            "total_amount": 220000,
            "paid_amount": 220000,
            "payment_method": "MoMo",
            "payment_status": "Paid",
            "order_status": "Confirmed",
            "risk_score": "Green",
        },
        {
            "order_id": "ORD_CANCELLED_MISMATCH",
            "timestamp": "2026-12-03 10:05:00",
            "customer_phone": "0901111111",
            "items": [],
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Q1",
            "total_quantity": 1,
            "total_amount": 220000,
            "paid_amount": 170000,
            "payment_method": "MoMo",
            "payment_status": "Mismatch",
            "order_status": "Cancelled",
            "risk_score": "Green",
        },
        {
            "order_id": "ORD_OVERPAID",
            "timestamp": "2026-12-03 10:10:00",
            "customer_phone": "0901111111",
            "items": [],
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Q1",
            "total_quantity": 1,
            "total_amount": 220000,
            "paid_amount": 250000,
            "payment_method": "MoMo",
            "payment_status": "Mismatch",
            "order_status": "Pending",
            "risk_score": "Green",
        },
        # Bug 9: Dòng rỗng / dữ liệu thiếu từ Google Sheets không làm sập Dashboard 500
        {
            "order_id": "ORD_BLANK_NUMS",
            "timestamp": "2026-12-03 10:15:00",
            "customer_phone": "",
            "items": [],
            "delivery_city": "",
            "delivery_address": "",
            "total_quantity": "",
            "total_amount": "",
            "paid_amount": "",
            "payment_method": "COD",
            "payment_status": "Pending",
            "order_status": "Pending",
            "risk_score": "Green",
        },
    ]

    with (
        patch("src.routers.orders.get_all_orders", return_value=locked_orders),
        patch("src.routers.orders.update_order_payment"),
    ):
        res_downgrade = client.patch("/orders/ORD_PAID/payment", json={"paid_amount": 170000})
        assert res_downgrade.status_code == 400
        res_pay_cancelled = client.patch("/orders/ORD_CANCELLED_MISMATCH/payment", json={"paid_amount": 220000})
        assert res_pay_cancelled.status_code == 400

    # Bug 8 & Bug 9: Dashboard bỏ qua Mismatch đã Cancelled, tính đúng overpaid & biểu đồ khớp paid_revenue
    with (
        patch("src.routers.dashboard.get_all_orders", return_value=locked_orders),
        patch("src.routers.dashboard.get_all_products", return_value=[]),
        patch("src.routers.dashboard.get_all_customers", return_value=[]),
    ):
        dash = client.get("/dashboard/summary")
        assert dash.status_code == 200
        body = dash.json()
        assert [m["order_id"] for m in body["mismatch_orders"]] == ["ORD_OVERPAID"]
        assert body["mismatch_orders"][0]["overpaid"] == 30000
        assert body["charts"]["revenue_by_date"][0]["revenue"] == body["kpis"]["paid_revenue"] == 220000

    # Bug 9: Endpoint đọc trả 503 thay vì 500 khi mất kết nối Google Sheets
    with patch("src.main.get_all_products", side_effect=OSError("Missing credentials.json")):
        assert client.get("/products").status_code == 503
    with patch("src.routers.orders.get_all_orders", side_effect=OSError("Missing credentials.json")):
        assert client.get("/orders").status_code == 503

    # Bug 10: Đồng nghĩa tỉnh/thành ("TP.HCM" vs "Hồ Chí Minh" / "Sài Gòn") -> is_different_city == 0
    feat = extract_features(
        "COD",
        "TP Hồ Chí Minh",
        400000,
        1,
        FAKE_CUSTOMERS["0901111111"],
        datetime(2026, 12, 3, 14, 0),
    )
    assert feat["is_different_city"] == 0


def test_promo_expiry_clear_and_momo_revoke() -> None:
    from datetime import datetime, timedelta
    import src.routers.chat as chat_router
    from src.routers.orders import DISCOUNT_CODES

    # 1. Promo gửi riêng cho SĐT VIP & hết hạn tự động vô hiệu hóa
    res_vip = client.post(
        "/promotions/broadcast",
        json={
            "title": "Ưu đãi VIP",
            "content": "Giảm 25% khi thanh toán qua MoMo",
            "discount_code": "VIP25",
            "target_phone": "0901111111",
            "duration_minutes": 30,
        },
    )
    assert res_vip.status_code == 200
    assert anon_client.get("/promotions/latest?phone=0901111111", headers=OTHER_HEADERS).json() is None
    assert anon_client.get("/promotions/latest", headers=VIP_HEADERS).json()["discount_code"] == "VIP25"

    SESSION_PHONES["sess_other"] = "0381234567"
    _, check_other, _, _ = _build_tools("sess_other")
    assert check_other("VIP25")["valid"] is False

    SESSION_PHONES["sess_vip"] = "0901111111"
    _, check_vip, _, _ = _build_tools("sess_vip")
    assert check_vip("VIP25")["valid"] is True

    # Giả lập hết hạn -> mã tự động mất hiệu lực
    past = datetime.now() - timedelta(minutes=1)
    DISCOUNT_CODES["VIP25"]["expires_at"] = past
    chat_router.LATEST_PROMO_EXPIRES_AT = past
    assert check_vip("VIP25")["valid"] is False
    assert client.get("/promotions/latest?admin=true").json() is None

    # Quản lý bật lại rồi chủ động bấm "Tắt khuyến mãi"
    client.post(
        "/promotions/broadcast",
        json={"title": "Flash Sale", "content": "Giảm 15% toàn shop", "discount_code": "FLASH15"},
    )
    assert check_vip("FLASH15")["valid"] is True
    assert client.post("/promotions/clear").status_code == 200
    assert check_vip("FLASH15")["valid"] is False
    assert client.get("/promotions/latest").json() is None

    # 2. Thu hồi đơn MoMo đang chờ quét QR (hoàn kho, không hủy nhầm COD hoặc đơn đã Paid)
    products_state = [{"product_id": "P001", "product_name": "Áo Thun Basic", "price": 200000, "stock_quantity": 10}]
    revoke_orders: list[dict] = []

    def update_stock_state(updates: list[tuple[int, int]]) -> None:
        for _, new_qty in updates:
            products_state[0]["stock_quantity"] = new_qty

    with (
        patch("src.routers.orders.get_all_products", side_effect=lambda: [dict(products_state[0])]),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", side_effect=lambda d: f"ORD_REV_{len(revoke_orders) + 1:03d}"),
        patch("src.routers.orders.append_order", side_effect=lambda r: revoke_orders.append(dict(r))),
        patch("src.routers.orders.update_product_stocks", side_effect=update_stock_state),
        patch("src.routers.orders.append_customer_if_new"),
        patch("src.routers.orders.get_all_orders", side_effect=lambda: format_orders_for_read(revoke_orders)),
        patch(
            "src.routers.orders.update_order_status",
            side_effect=lambda row, st: revoke_orders[row - 2].__setitem__("order_status", st),
        ),
        patch(
            "src.routers.orders.update_order_payment",
            side_effect=lambda row, paid, st: (
                revoke_orders[row - 2].__setitem__("paid_amount", paid),
                revoke_orders[row - 2].__setitem__("payment_status", st),
            ),
        ),
    ):
        SESSION_ARTIFACTS["sess_rev"] = {"order_summary": None, "vietqr": None, "cancelled_order_id": None}
        _, _, tao_don, huy_don = _build_tools("sess_rev")

        # Tạo đơn MoMo -> tồn kho giảm 10 -> 8
        created_momo = tao_don(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Q1",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 2}],
        )
        momo_id = created_momo["order_id"]
        assert products_state[0]["stock_quantity"] == 8

        # Khách đổi ý / đổi món -> AI gọi huy_don (không cần truyền mã vẫn nhớ đơn MoMo đang chờ)
        SESSION_ARTIFACTS["sess_rev"] = {"order_summary": None, "vietqr": None, "cancelled_order_id": None}
        cancel_res = huy_don(reason="Khách muốn đổi sang mẫu khác")
        assert cancel_res["success"] is True
        assert cancel_res["cancelled_order_id"] == momo_id
        assert SESSION_ARTIFACTS["sess_rev"]["cancelled_order_id"] == momo_id
        assert revoke_orders[0]["order_status"] == "Cancelled"
        assert products_state[0]["stock_quantity"] == 10

        # Đơn COD -> từ chối tự động thu hồi
        SESSION_ARTIFACTS["sess_rev"] = {"order_summary": None, "vietqr": None, "cancelled_order_id": None}
        created_cod = tao_don(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Q1",
            payment_method="COD",
            items=[{"product_id": "P001", "qty": 1}],
        )
        cod_cancel = huy_don(order_id=created_cod["order_id"])
        assert cod_cancel["success"] is False
        assert revoke_orders[1]["order_status"] == "Pending"
        assert products_state[0]["stock_quantity"] == 9

        # Đơn MoMo đã thanh toán Paid -> không cho revoke khi hết giờ đếm ngược
        SESSION_ARTIFACTS["sess_rev"] = {"order_summary": None, "vietqr": None, "cancelled_order_id": None}
        paid_momo = tao_don(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Q1",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 1}],
        )
        paid_id = paid_momo["order_id"]
        assert client.patch(f"/orders/{paid_id}/payment", json={"paid_amount": 200000}).status_code == 200
        assert client.post(f"/orders/{paid_id}/revoke").status_code == 400

        # Đơn MoMo hết hạn 5 phút chưa thanh toán -> POST /orders/{id}/revoke hủy đơn & hoàn kho
        SESSION_ARTIFACTS["sess_rev"] = {"order_summary": None, "vietqr": None, "cancelled_order_id": None}
        expired_momo = tao_don(
            customer_phone="0901111111",
            customer_name="Minh Anh",
            delivery_city="TP.HCM",
            delivery_address="123 Q1",
            payment_method="MoMo",
            items=[{"product_id": "P001", "qty": 3}],
        )
        assert products_state[0]["stock_quantity"] == 5
        res_exp = client.post(f"/orders/{expired_momo['order_id']}/revoke")
        assert res_exp.status_code == 200
        assert res_exp.json()["order_status"] == "Cancelled"
        assert products_state[0]["stock_quantity"] == 8


def test_recipient_name_override_and_chat_context() -> None:
    from unittest.mock import MagicMock
    from src.services.ai_agent import SESSIONS, chat_with_agent, reset_session

    gift_orders: list[dict] = [
        # Đơn cũ chưa có cột recipient_name -> tự fallback về tên chủ SĐT
        {
            "order_id": "ORD_LEGACY_001",
            "timestamp": "2026-12-03 09:00:00",
            "customer_phone": "0901111111",
            "items_json": "[]",
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Q1",
            "total_quantity": 1,
            "total_amount": 220000,
            "paid_amount": 220000,
            "payment_method": "MoMo",
            "payment_status": "Paid",
            "order_status": "Completed",
            "risk_score": "Green",
        }
    ]

    with (
        patch("src.routers.orders.get_all_products", return_value=FAKE_PRODUCTS),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", return_value="ORD_GIFT_002"),
        patch("src.routers.orders.append_order", side_effect=lambda r: gift_orders.append(dict(r))),
        patch("src.routers.orders.update_product_stocks"),
        patch("src.routers.orders.append_customer_if_new"),
        patch("src.routers.orders.get_all_orders", side_effect=lambda: format_orders_for_read(gift_orders)),
        patch(
            "src.routers.orders.update_order_payment",
            side_effect=lambda row, paid, st: (
                gift_orders[row - 2].__setitem__("paid_amount", paid),
                gift_orders[row - 2].__setitem__("payment_status", st),
            ),
        ),
        patch("src.routers.dashboard.get_all_orders", side_effect=lambda: format_orders_for_read(gift_orders)),
        patch("src.routers.dashboard.get_all_products", return_value=FAKE_PRODUCTS),
        patch("src.routers.dashboard.get_all_customers", return_value=list(FAKE_CUSTOMERS.values())),
    ):
        res = client.post(
            "/orders",
            json={
                "customer_phone": "0901111111",
                "customer_name": "Trần Văn B",
                "delivery_city": "TP.HCM",
                "delivery_address": "456 Lê Lợi, Q1",
                "payment_method": "MoMo",
                "items": [{"product_id": "P001", "qty": 1}],
            },
        )
        assert res.status_code == 201
        created = res.json()
        assert created["customer_name"] == "Minh Anh"
        assert created["recipient_name"] == "Trần Văn B"
        assert gift_orders[-1]["recipient_name"] == "Trần Văn B"
        assert FAKE_CUSTOMERS["0901111111"]["customer_name"] == "Minh Anh"

        # Giả lập chuyển thiếu để kiểm tra bảng Mismatch trên Dashboard cũng giữ đúng recipient_name
        assert client.patch("/orders/ORD_GIFT_002/payment", json={"paid_amount": 170000}).status_code == 200

        dash = client.get("/dashboard/summary").json()
        newest_order, legacy_order = dash["orders"][0], dash["orders"][1]
        assert newest_order["recipient_name"] == "Trần Văn B"
        assert newest_order["customer_name"] == "Minh Anh"
        assert legacy_order["recipient_name"] == "Minh Anh"
        assert legacy_order["customer_name"] == "Minh Anh"
        assert dash["mismatch_orders"][0]["recipient_name"] == "Trần Văn B"
        assert dash["mismatch_orders"][0]["customer_name"] == "Minh Anh"

    # Kiểm tra ngữ cảnh SĐT + tên đăng ký gửi vào Gemini session
    fake_chat = MagicMock()
    fake_chat.send_message.return_value = MagicMock(text="Dạ anh/chị đặt cho Minh Anh hay người nhận khác ạ?")
    SESSIONS["sess_ctx"] = fake_chat
    try:
        with patch("src.services.ai_agent.find_customer", side_effect=find_fake_customer):
            chat_with_agent("sess_ctx", "Mình chốt 1 áo P001", customer_phone="0901111111")
            sent_known = fake_chat.send_message.call_args[0][0]
            assert "Tên đăng ký của SĐT này: Minh Anh" in sent_known

            chat_with_agent("sess_ctx", "Mình chốt 1 áo P001", customer_phone="0912345678")
            sent_new = fake_chat.send_message.call_args[0][0]
            assert "Chưa có tên đăng ký trong hệ thống" in sent_new
    finally:
        reset_session("sess_ctx")


def test_auth_login_register_and_rbac() -> None:
    from unittest.mock import MagicMock
    from src.services.ai_agent import SESSIONS, reset_session

    auth_customers: dict[str, dict] = {
        "0901111111": {
            "customer_phone": "0901111111",
            "customer_name": "Minh Anh",
            "default_city": "TP.HCM",
            "total_successful_orders": 8,
            "total_cancelled_orders": 0,
            "average_order_value": 450000,
            "password_hash": "",
        }
    }

    def fake_find_auth(phone: str) -> dict | None:
        row = auth_customers.get(phone)
        return dict(row) if row else None

    def fake_create_account(phone: str, name: str, city: str, password_hash: str) -> None:
        auth_customers[phone] = {
            "customer_phone": phone,
            "customer_name": name,
            "default_city": city,
            "total_successful_orders": 0,
            "total_cancelled_orders": 0,
            "average_order_value": 0,
            "password_hash": password_hash,
        }

    # 1. Chưa đăng nhập -> chặn toàn bộ route nhạy cảm
    assert anon_client.get("/dashboard/summary").status_code == 401
    assert anon_client.post("/promotions/broadcast", json={"title": "A", "content": "B"}).status_code == 401
    assert anon_client.post("/chat", json={"session_id": "s1", "message": "Hi"}).status_code == 401
    assert anon_client.get("/orders").status_code == 401

    # 2. Đăng nhập Admin + kiểm tra /auth/me
    assert anon_client.post("/auth/login", json={"identifier": ADMIN_USERNAME, "password": "wrong"}).status_code == 401
    admin_res = anon_client.post("/auth/login", json={"identifier": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
    assert admin_res.status_code == 200
    assert admin_res.json()["role"] == "admin"
    admin_hdr = {"Authorization": f"Bearer {admin_res.json()['token']}"}
    assert anon_client.get("/auth/me", headers=admin_hdr).json()["role"] == "admin"
    # Admin không được dùng khung chat khách hàng
    assert anon_client.post("/chat", json={"session_id": "s_adm", "message": "Hi"}, headers=admin_hdr).status_code == 403

    with (
        patch("src.routers.auth.find_customer_with_auth", side_effect=fake_find_auth),
        patch("src.routers.auth.create_customer_account", side_effect=fake_create_account),
    ):
        # 3. Khách demo cũ (chưa có password_hash) đăng nhập bằng mật khẩu mặc định
        assert anon_client.post("/auth/login", json={"identifier": "0901111111", "password": "sai"}).status_code == 401
        demo_login = anon_client.post(
            "/auth/login",
            json={"identifier": "0901111111", "password": DEFAULT_DEMO_PASSWORD},
        )
        assert demo_login.status_code == 200
        assert demo_login.json()["role"] == "customer"
        assert demo_login.json()["user"]["customer_name"] == "Minh Anh"

        # 4. Đăng ký khách hàng mới -> băm mật khẩu PBKDF2, chặn trùng SĐT, đăng nhập bằng mật khẩu riêng
        reg_res = anon_client.post(
            "/auth/register",
            json={
                "customer_phone": "0912345678",
                "customer_name": "Phạm Thanh Hà",
                "default_city": "Đà Nẵng",
                "password": "secretPassword99",
            },
        )
        assert reg_res.status_code == 201
        assert reg_res.json()["role"] == "customer"
        saved_hash = auth_customers["0912345678"]["password_hash"]
        assert saved_hash.startswith("pbkdf2$") and "secretPassword99" not in saved_hash

        # Trùng SĐT trả về 409
        dup_res = anon_client.post(
            "/auth/register",
            json={
                "customer_phone": "0912345678",
                "customer_name": "Khác",
                "default_city": "Hà Nội",
                "password": "anotherPassword",
            },
        )
        assert dup_res.status_code == 409

        # Khách đã có password_hash không dùng được mật khẩu mặc định 123456
        assert (
            anon_client.post(
                "/auth/login",
                json={"identifier": "0912345678", "password": DEFAULT_DEMO_PASSWORD},
            ).status_code
            == 401
        )
        new_login = anon_client.post(
            "/auth/login",
            json={"identifier": "0912345678", "password": "secretPassword99"},
        )
        assert new_login.status_code == 200
        cust_hdr = {"Authorization": f"Bearer {new_login.json()['token']}"}

    # 5. Phân quyền chặt: Khách không vào được Dashboard, không giả mạo được SĐT hoặc thanh toán đơn người khác
    assert anon_client.get("/dashboard/summary", headers=cust_hdr).status_code == 403
    assert anon_client.post("/promotions/clear", headers=cust_hdr).status_code == 403

    fake_chat = MagicMock()
    fake_chat.send_message.return_value = MagicMock(text="Xin chào Phạm Thanh Hà!")
    SESSIONS["sess_spoof_check"] = fake_chat
    try:
        with patch("src.services.ai_agent.find_customer", side_effect=lambda p: auth_customers.get(p)):
            # Khách cố tình truyền customer_phone="0901111111" trong body vẫn bị ép về SĐT token "0912345678"
            chat_res = anon_client.post(
                "/chat",
                headers=cust_hdr,
                json={
                    "session_id": "sess_spoof_check",
                    "message": "Chào shop",
                    "customer_phone": "0901111111",
                },
            )
            assert chat_res.status_code == 200
            assert SESSION_PHONES["sess_spoof_check"] == "0912345678"
            sent_prompt = fake_chat.send_message.call_args[0][0]
            assert "0912345678" in sent_prompt and "Phạm Thanh Hà" in sent_prompt

            # Khách khác không được dùng chung hoặc reset session_id này
            assert (
                anon_client.post(
                    "/chat",
                    headers=VIP_HEADERS,
                    json={"session_id": "sess_spoof_check", "message": "Chiếm phiên"},
                ).status_code
                == 403
            )
            assert anon_client.post("/chat/reset?session_id=sess_spoof_check", headers=VIP_HEADERS).status_code == 403
    finally:
        reset_session("sess_spoof_check")

    # Khách B không được thanh toán hoặc thu hồi đơn của Khách A
    sample_orders = [
        {
            "order_id": "ORD_VIP_ONLY",
            "timestamp": "2026-12-03 12:00:00",
            "customer_phone": "0901111111",
            "items": [],
            "delivery_city": "TP.HCM",
            "delivery_address": "123 Q1",
            "total_quantity": 1,
            "total_amount": 220000,
            "paid_amount": 0,
            "payment_method": "MoMo",
            "payment_status": "Pending",
            "order_status": "Pending",
            "risk_score": "Green",
        }
    ]
    with patch("src.routers.orders.get_all_orders", return_value=sample_orders):
        assert (
            anon_client.patch(
                "/orders/ORD_VIP_ONLY/payment",
                headers=cust_hdr,
                json={"paid_amount": 220000},
            ).status_code
            == 403
        )
        assert anon_client.post("/orders/ORD_VIP_ONLY/revoke", headers=cust_hdr).status_code == 403

    # 6. Phục vụ giao diện tĩnh & bỏ hẳn dropdown chọn khách demo
    root_res = anon_client.get("/", follow_redirects=False)
    assert root_res.status_code in (302, 307) and root_res.headers["location"] == "/login/"
    assert anon_client.get("/login/").status_code == 200
    assert anon_client.get("/dashboard/").status_code == 200
    cust_html_res = anon_client.get("/customer/")
    assert cust_html_res.status_code == 200
    assert "persona-select" not in cust_html_res.text
    assert "user-identity" in cust_html_res.text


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

    def fake_update_customer_stats(phone: str, success: int, cancelled: int, aov: int) -> None:
        FAKE_CUSTOMERS[phone]["total_successful_orders"] = success
        FAKE_CUSTOMERS[phone]["total_cancelled_orders"] = cancelled
        FAKE_CUSTOMERS[phone]["average_order_value"] = aov

    def fake_get_customers() -> list[dict]:
        return list(FAKE_CUSTOMERS.values())

    with (
        patch("src.routers.orders.get_all_products", return_value=FAKE_PRODUCTS),
        patch("src.routers.orders.find_customer", side_effect=find_fake_customer),
        patch("src.routers.orders.next_order_id", side_effect=fake_next_order_id),
        patch("src.routers.orders.append_order", side_effect=fake_append_order),
        patch("src.routers.orders.update_product_stocks", side_effect=fake_update_stocks),
        patch("src.routers.orders.append_customer_if_new"),
        patch("src.routers.orders.update_customer_stats", side_effect=fake_update_customer_stats),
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

    test_concurrent_orders_no_oversell()
    test_zero_amount_momo_and_no_duplicate_tool_order()
    test_bugs_7_8_9_10()
    test_promo_expiry_clear_and_momo_revoke()
    test_recipient_name_override_and_chat_context()
    test_auth_login_register_and_rbac()

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    run_checks()
