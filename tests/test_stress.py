"""
Bộ Stress Test & Concurrency Verification cho MoMo Demo Shop (B2C + Backend + B2B).
Mock trực tiếp ở tầng thấp nhất (`src.db.sheets._worksheets`) để kiểm tra toàn bộ
logic thật của hệ thống: TTL Cache 5s, Single-Flight Lock, ORDER_LOCK, hoàn kho dự phòng
(compensating rollback), tách biệt Promo toàn shop & VIP, khóa phiên AI và bảo toàn tồn kho.

Chạy bằng lệnh:
    python -m tests.test_stress
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
from datetime import timedelta
import socket
import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch

import gspread
import requests
import uvicorn

from src.db import sheets as sheets_db
from src.main import app
from src.routers import chat as chat_router
from src.routers import orders as orders_router
from src.services import ai_agent


def _make_api_error(code: int = 429, msg: str = "Quota exceeded") -> gspread.exceptions.APIError:
    resp = MagicMock()
    resp.status_code = code
    resp.text = msg
    resp.json.return_value = {"error": {"code": code, "message": msg}}
    return gspread.exceptions.APIError(resp)


class FakeWorksheet:
    """Giả lập gspread.Worksheet có khóa nội bộ, độ trễ mạng thực tế và đếm số lệnh HTTP."""

    def __init__(
        self,
        name: str,
        headers: list[str],
        rows: list[dict[str, Any]],
        counter_lock: threading.Lock,
        counters: dict[str, int],
        latency_sec: float,
    ) -> None:
        self.name = name
        self.headers = list(headers)
        self._rows = [copy.deepcopy(r) for r in rows]
        self._lock = counter_lock
        self._counters = counters
        self._latency = latency_sec
        self.fail_next_batch_update = False
        self.fail_next_append_row = False

    def _sleep(self) -> None:
        if self._latency > 0:
            time.sleep(self._latency)

    def row_values(self, row: int) -> list[str]:
        self._sleep()
        with self._lock:
            self._counters["reads"] += 1
            if row == 1:
                return list(self.headers)
            idx = row - 2
            if 0 <= idx < len(self._rows):
                return [str(self._rows[idx].get(h, "")) for h in self.headers]
            return []

    def col_values(self, col: int) -> list[str]:
        self._sleep()
        with self._lock:
            self._counters["reads"] += 1
            key = self.headers[col - 1]
            return [key] + [str(r.get(key, "")) for r in self._rows]

    def get_all_records(self, numericise_ignore: list[int] | None = None) -> list[dict[str, Any]]:
        self._sleep()
        with self._lock:
            self._counters["reads"] += 1
            return [copy.deepcopy(r) for r in self._rows]

    def append_row(self, values: list[Any], value_input_option: str = "RAW") -> None:
        self._sleep()
        with self._lock:
            self._counters["writes"] += 1
            if self.fail_next_append_row:
                self.fail_next_append_row = False
                raise _make_api_error(429, f"{self.name}.append_row quota exceeded")
            row_dict = {
                h: (values[i] if i < len(values) else "")
                for i, h in enumerate(self.headers)
            }
            self._rows.append(row_dict)

    def update(self, range_name: str, values: list[list[Any]], value_input_option: str = "RAW") -> None:
        self._sleep()
        with self._lock:
            self._counters["writes"] += 1
            if range_name == "N1" and values and values[0]:
                col_name = str(values[0][0])
                if col_name not in self.headers:
                    self.headers.append(col_name)

    def batch_update(self, body: list[dict[str, Any]], value_input_option: str = "RAW") -> None:
        self._sleep()
        with self._lock:
            self._counters["writes"] += 1
            if self.fail_next_batch_update:
                self.fail_next_batch_update = False
                raise _make_api_error(429, f"{self.name}.batch_update quota exceeded")

            for entry in body:
                rng = str(entry["range"])
                vals = entry["values"][0]
                if ":" in rng:
                    start_cell, end_cell = rng.split(":")
                    start_col = ord(start_cell[0]) - ord("A")
                    end_col = ord(end_cell[0]) - ord("A")
                    row_num = int(start_cell[1:])
                    for offset, col_idx in enumerate(range(start_col, end_col + 1)):
                        self._rows[row_num - 2][self.headers[col_idx]] = vals[offset]
                else:
                    col_idx = ord(rng[0]) - ord("A")
                    row_num = int(rng[1:])
                    self._rows[row_num - 2][self.headers[col_idx]] = vals[0]


class SimulatedWorkbookCluster:
    def __init__(self, latency_sec: float = 0.08) -> None:
        self.lock = threading.Lock()
        self.counters = {"reads": 0, "writes": 0}
        self.ws_products = FakeWorksheet(
            "Products",
            ["product_id", "product_name", "category", "price", "stock_quantity", "description"],
            [
                {
                    "product_id": "P001",
                    "product_name": "Áo Thun Basic Cotton Trắng",
                    "category": "Áo",
                    "price": 220000,
                    "stock_quantity": 30,
                    "description": "Cotton 250gsm",
                },
                {
                    "product_id": "P004",
                    "product_name": "Áo Hoodie Nỉ Bông Xám Tiêu",
                    "category": "Áo",
                    "price": 490000,
                    "stock_quantity": 2,
                    "description": "Nỉ bông 380gsm",
                },
                {
                    "product_id": "P006",
                    "product_name": "Quần Jeans Ống Suông Xanh Nhạt",
                    "category": "Quần",
                    "price": 480000,
                    "stock_quantity": 20,
                    "description": "Denim 13oz",
                },
            ],
            self.lock,
            self.counters,
            latency_sec,
        )
        self.ws_orders = FakeWorksheet(
            "Orders",
            list(sheets_db.ORDER_COLUMNS),
            [],
            self.lock,
            self.counters,
            latency_sec,
        )
        self.ws_customers = FakeWorksheet(
            "Customers",
            [
                "customer_phone",
                "customer_name",
                "default_city",
                "total_successful_orders",
                "total_cancelled_orders",
                "average_order_value",
            ],
            [
                {
                    "customer_phone": "0901111111",
                    "customer_name": "Nguyễn Minh Anh",
                    "default_city": "TP.HCM",
                    "total_successful_orders": 5,
                    "total_cancelled_orders": 0,
                    "average_order_value": 450000,
                },
                {
                    "customer_phone": "0381234567",
                    "customer_name": "Hoàng Khánh Linh",
                    "default_city": "TP.HCM",
                    "total_successful_orders": 2,
                    "total_cancelled_orders": 0,
                    "average_order_value": 350000,
                },
                {
                    "customer_phone": "0909999999",
                    "customer_name": "Lý Văn Hoàng",
                    "default_city": "TP.HCM",
                    "total_successful_orders": 0,
                    "total_cancelled_orders": 5,
                    "average_order_value": 900000,
                },
            ],
            self.lock,
            self.counters,
            latency_sec,
        )

    def reset_counters(self) -> None:
        with self.lock:
            self.counters["reads"] = 0
            self.counters["writes"] = 0

    def worksheets(self):
        return self.ws_products, self.ws_orders, self.ws_customers


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_stress_suite() -> None:
    cluster = SimulatedWorkbookCluster(latency_sec=0.08)
    sheets_db.invalidate_sheets_cache()
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    ws_patch = patch("src.db.sheets._worksheets", side_effect=cluster.worksheets)
    ws_patch.start()

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    for _ in range(40):
        try:
            if requests.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    initial_stocks = {
        p["product_id"]: int(p["stock_quantity"]) for p in cluster.ws_products._rows
    }

    try:
        print("=" * 74)
        print("CHẠY BỘ STRESS TEST & VERIFICATION ĐA LUỒNG (8 KỊCH BẢN KHẮT KHE)")
        print("=" * 74)

        accounts = [
            ("0901111111", "Nguyễn Minh Anh", "TP.HCM", "123 Nguyễn Huệ", "MoMo"),
            ("0381234567", "Hoàng Khánh Linh", "TP.HCM", "77 Cộng Hòa", "MoMo"),
            ("0909999999", "Lý Văn Hoàng", "Hà Nội", "18 Giải Phóng", "COD"),
            ("0912345678", "Khách Vãng Lai Mới", "Đà Nẵng", "99 Bạch Đằng", "MoMo"),
        ]

        # ------------------------------------------------------------------
        # TEST 1: 4 khách hàng đồng thời tranh mua P004 (kho chỉ còn 2 chiếc)
        # ------------------------------------------------------------------
        cluster.reset_counters()

        def place_scarce_order(acc: tuple[str, str, str, str, str]) -> tuple[int, float, dict]:
            phone, name, city, addr, method = acc
            t0 = time.perf_counter()
            res = requests.post(
                f"{base_url}/orders",
                json={
                    "customer_phone": phone,
                    "customer_name": name,
                    "delivery_city": city,
                    "delivery_address": addr,
                    "payment_method": method,
                    "items": [{"product_id": "P004", "qty": 1}],
                },
                timeout=20,
            )
            return res.status_code, time.perf_counter() - t0, res.json()

        with ThreadPoolExecutor(max_workers=4) as pool:
            t1_results = list(pool.map(place_scarce_order, accounts))

        ok_t1 = [r for r in t1_results if r[0] == 201]
        rej_t1 = [r for r in t1_results if r[0] == 400]
        p004_stock = int(cluster.ws_products._rows[1]["stock_quantity"])
        assert len(ok_t1) == 2 and len(rej_t1) == 2 and p004_stock == 0
        assert len({r[2]["order_id"] for r in ok_t1}) == 2
        print(f"[PASS] TEST 1 (Chống bán âm kho 4 luồng): 2 đơn thành công, 2 đơn bị chặn, kho P004 = {p004_stock}")

        # ------------------------------------------------------------------
        # TEST 2: Đua song song 2 cú click Thanh toán + 1 luồng Hết hạn QR (Revoke)
        # ------------------------------------------------------------------
        res_momo = requests.post(
            f"{base_url}/orders",
            json={
                "customer_phone": "0901111111",
                "customer_name": "Nguyễn Minh Anh",
                "delivery_city": "TP.HCM",
                "delivery_address": "123 Nguyễn Huệ",
                "payment_method": "MoMo",
                "items": [{"product_id": "P001", "qty": 2}],
            },
            timeout=15,
        ).json()
        race_oid = res_momo["order_id"]
        race_amt = res_momo["total_amount"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            f1 = pool.submit(
                requests.patch,
                f"{base_url}/orders/{race_oid}/payment",
                json={"paid_amount": race_amt},
                timeout=15,
            )
            f2 = pool.submit(
                requests.patch,
                f"{base_url}/orders/{race_oid}/payment",
                json={"paid_amount": race_amt},
                timeout=15,
            )
            f3 = pool.submit(
                requests.post, f"{base_url}/orders/{race_oid}/revoke", timeout=15
            )
            codes = [f1.result().status_code, f2.result().status_code, f3.result().status_code]

        assert codes.count(200) == 1 and codes.count(400) == 2
        print(f"[PASS] TEST 2 (Race condition Thanh toán vs Thu hồi QR): mã phản hồi = {codes}")

        # ------------------------------------------------------------------
        # TEST 3: Đo Quota Google Sheets với TTL Cache 5s (4 khách + 2 tab Dashboard B2B)
        # ------------------------------------------------------------------
        sheets_db.invalidate_sheets_cache()
        cluster.reset_counters()

        def simulate_customer_flow(idx: int) -> None:
            phone, name, city, addr, method = accounts[idx]
            sid = f"stress_sess_{idx}"
            # Giả lập khách nhắn 2 tin (có gọi find_customer) + hỏi kho + chốt đơn + thanh toán
            sheets_db.find_customer(phone)
            sheets_db.find_customer(phone)
            kiem_tra_ton_kho, _, tao_don_hang, _ = ai_agent._build_tools(sid)
            kiem_tra_ton_kho("Áo")
            res_order = tao_don_hang(
                customer_phone=phone,
                customer_name=name,
                delivery_city=city,
                delivery_address=addr,
                payment_method=method,
                items=[{"product_id": "P001", "qty": 1}],
            )
            assert res_order["success"] is True
            if method == "MoMo":
                r_pay = requests.patch(
                    f"{base_url}/orders/{res_order['order_id']}/payment",
                    json={"paid_amount": res_order["total_amount"]},
                    timeout=15,
                )
                assert r_pay.status_code == 200

        def simulate_two_dashboards() -> None:
            # 2 tab Dashboard B2B cùng mở và gọi tổng cộng 24 request /dashboard/summary
            for _ in range(24):
                r = requests.get(f"{base_url}/dashboard/summary", timeout=15)
                assert r.status_code == 200

        with ThreadPoolExecutor(max_workers=6) as pool:
            d_fut = pool.submit(simulate_two_dashboards)
            c_futs = [pool.submit(simulate_customer_flow, i) for i in range(4)]
            for f in as_completed(c_futs):
                f.result()
            d_fut.result()

        reads_used = cluster.counters["reads"]
        writes_used = cluster.counters["writes"]
        assert reads_used < 35, f"Reads quá cao ({reads_used}/60), nguy cơ chạm trần Google Sheets!"
        print(
            f"[PASS] TEST 3 (TTL Cache + Single-Flight dưới tải 4 khách + 24 lượt tải Dashboard): "
            f"chỉ tốn {reads_used} reads & {writes_used} writes (an toàn dưới ngưỡng 60/phút!)"
        )

        # ------------------------------------------------------------------
        # TEST 4: Cách ly vòng đời mã giảm giá (VIP25 hết hạn không xóa nhầm SALE15 còn hạn)
        # ------------------------------------------------------------------
        requests.post(f"{base_url}/promotions/clear", timeout=10)
        requests.post(
            f"{base_url}/promotions/broadcast",
            json={
                "title": "Sale Toàn Shop",
                "content": "Giảm 15% toàn bộ đơn hàng",
                "discount_code": "SALE15",
                "duration_minutes": 60,
            },
            timeout=10,
        )
        requests.post(
            f"{base_url}/promotions/broadcast",
            json={
                "title": "Quà Riêng VIP",
                "content": "Giảm 25% qua MoMo",
                "discount_code": "VIP25",
                "target_phone": "0901111111",
                "duration_minutes": 1,
            },
            timeout=10,
        )
        vip_promo = requests.get(
            f"{base_url}/promotions/latest", params={"phone": "0901111111"}, timeout=10
        ).json()
        normal_promo = requests.get(
            f"{base_url}/promotions/latest", params={"phone": "0381234567"}, timeout=10
        ).json()
        assert vip_promo is not None and vip_promo["discount_code"] == "VIP25"
        assert normal_promo is None  # Khớp thiết kế 1 banner hiện hành cho đúng đối tượng

        # Cho VIP25 hết hạn -> chỉ gỡ mã VIP25, mã SALE15 (hạn 60 phút) khách thường vừa lưu vẫn dùng thanh toán được!
        with chat_router.PROMO_LOCK:
            assert chat_router.LATEST_PROMO_EXPIRES_AT is not None
            past_exp = chat_router.LATEST_PROMO_EXPIRES_AT - timedelta(minutes=5)
            chat_router.LATEST_PROMO_EXPIRES_AT = past_exp
            orders_router.DISCOUNT_CODES["VIP25"]["expires_at"] = past_exp

        assert requests.get(f"{base_url}/promotions/latest", params={"phone": "0901111111"}, timeout=10).json() is None
        assert orders_router.validate_discount_code("VIP25", customer_phone="0901111111")["valid"] is False
        assert orders_router.validate_discount_code("SALE15")["valid"] is True
        requests.post(f"{base_url}/promotions/clear", timeout=10)
        print("[PASS] TEST 4 (Cách ly hạn mã giảm giá): mã VIP hết hạn chỉ thu hồi VIP25, không xóa nhầm mã SALE15 khách khác đang chốt đơn")

        # ------------------------------------------------------------------
        # TEST 5: Bảo toàn dữ liệu & Hoàn kho dự phòng (Compensating Rollback) khi lỗi 429
        # ------------------------------------------------------------------
        orders_before = len(cluster.ws_orders._rows)
        stock_p006_before = int(cluster.ws_products._rows[2]["stock_quantity"])

        # Kịch bản 5a: Lỗi ngay bước trừ kho -> không sinh đơn ma
        cluster.ws_products.fail_next_batch_update = True
        r_5a = requests.post(
            f"{base_url}/orders",
            json={
                "customer_phone": "0901111111",
                "customer_name": "Nguyễn Minh Anh",
                "delivery_city": "TP.HCM",
                "delivery_address": "123 Nguyễn Huệ",
                "payment_method": "COD",
                "items": [{"product_id": "P006", "qty": 2}],
            },
            timeout=15,
        )
        assert r_5a.status_code == 503
        assert len(cluster.ws_orders._rows) == orders_before
        assert int(cluster.ws_products._rows[2]["stock_quantity"]) == stock_p006_before

        # Kịch bản 5b: Trừ kho thành công nhưng lỗi đúng bước ghi đơn -> tự động hoàn lại kho P006!
        cluster.ws_orders.fail_next_append_row = True
        r_5b = requests.post(
            f"{base_url}/orders",
            json={
                "customer_phone": "0901111111",
                "customer_name": "Nguyễn Minh Anh",
                "delivery_city": "TP.HCM",
                "delivery_address": "123 Nguyễn Huệ",
                "payment_method": "COD",
                "items": [{"product_id": "P006", "qty": 2}],
            },
            timeout=15,
        )
        assert r_5b.status_code == 503
        assert len(cluster.ws_orders._rows) == orders_before
        assert int(cluster.ws_products._rows[2]["stock_quantity"]) == stock_p006_before
        print("[PASS] TEST 5 (Chống ghi đơn ma & tự động Rollback kho khi lỗi Google Sheets 429): bảo toàn 100%")

        # ------------------------------------------------------------------
        # TEST 6: Khóa phiên khi khách bấm 'Làm mới' (/chat/reset) đúng lúc AI đang tạo đơn
        # ------------------------------------------------------------------
        order_created_event = threading.Event()
        created_in_race: list[str] = []

        def slow_gemini_send(_prompt: str) -> Any:
            _, _, tao_don_hang, _ = ai_agent._build_tools("sess_race_reset")
            res = tao_don_hang(
                customer_phone="0901111111",
                customer_name="Nguyễn Minh Anh",
                delivery_city="TP.HCM",
                delivery_address="123 Nguyễn Huệ",
                payment_method="MoMo",
                items=[{"product_id": "P001", "qty": 1}],
            )
            created_in_race.append(res["order_id"])
            order_created_event.set()
            time.sleep(0.25)
            msg = MagicMock()
            msg.text = "Em đã tạo đơn thành công!"
            return msg

        fake_chat_sess = MagicMock()
        fake_chat_sess.send_message.side_effect = slow_gemini_send
        ai_agent.SESSIONS["sess_race_reset"] = fake_chat_sess

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_chat = pool.submit(
                requests.post,
                f"{base_url}/chat",
                json={
                    "session_id": "sess_race_reset",
                    "message": "Chốt cho mình 1 áo P001 MoMo",
                    "customer_phone": "0901111111",
                },
                timeout=15,
            )
            order_created_event.wait(timeout=5)
            f_reset = pool.submit(
                requests.post,
                f"{base_url}/chat/reset",
                params={"session_id": "sess_race_reset"},
                timeout=10,
            )
            chat_resp = f_chat.result().json()
            f_reset.result()

        assert chat_resp["vietqr"] is not None and chat_resp["order_summary"] is not None
        race_order_row = next(
            o for o in cluster.ws_orders._rows if o["order_id"] == created_in_race[0]
        )
        assert race_order_row["order_status"] == "Cancelled"
        print("[PASS] TEST 6 (Khóa phiên /chat vs /chat/reset): phản hồi không gãy, đơn MoMo treo tự thu hồi kho sau reset")

        # ------------------------------------------------------------------
        # TEST 7: Tạo 2 đơn MoMo liên tiếp chưa thanh toán -> tự thu hồi đơn 1, không rò rỉ kho
        # ------------------------------------------------------------------
        _, _, tao_don_s7, huy_don_s7 = ai_agent._build_tools("sess_double_momo")
        ai_agent.SESSION_ARTIFACTS["sess_double_momo"] = {
            "order_summary": None,
            "vietqr": None,
            "cancelled_order_id": None,
        }
        o1 = tao_don_s7("0901111111", "Minh Anh", "TP.HCM", "123 Q1", "MoMo", [{"product_id": "P001", "qty": 1}])
        ai_agent.SESSION_ARTIFACTS["sess_double_momo"] = {
            "order_summary": None,
            "vietqr": None,
            "cancelled_order_id": None,
        }
        o2 = tao_don_s7("0901111111", "Minh Anh", "TP.HCM", "123 Q1", "MoMo", [{"product_id": "P001", "qty": 1}])
        assert ai_agent.SESSION_ARTIFACTS["sess_double_momo"]["cancelled_order_id"] == o1["order_id"]
        huy_don_s7()

        o1_row = next(o for o in cluster.ws_orders._rows if o["order_id"] == o1["order_id"])
        o2_row = next(o for o in cluster.ws_orders._rows if o["order_id"] == o2["order_id"])
        assert o1_row["order_status"] == "Cancelled" and o2_row["order_status"] == "Cancelled"
        print("[PASS] TEST 7 (Đặt 2 đơn MoMo liên tiếp): đơn cũ tự động thu hồi & báo khóa QR, không giam tồn kho")

        # ------------------------------------------------------------------
        # TEST 8: Burst 8 luồng khách + chủ shop duyệt/hủy đồng thời -> Kiểm chứng bảo toàn tồn kho
        # ------------------------------------------------------------------
        def burst_worker(idx: int) -> None:
            phone, name, city, addr, _ = accounts[idx % len(accounts)]
            method = "MoMo" if idx % 2 == 0 else "COD"
            pid = "P001" if idx % 2 == 0 else "P006"
            r = requests.post(
                f"{base_url}/orders",
                json={
                    "customer_phone": phone,
                    "customer_name": f"{name} #{idx}",
                    "delivery_city": city,
                    "delivery_address": addr,
                    "payment_method": method,
                    "items": [{"product_id": pid, "qty": 1}],
                },
                timeout=20,
            )
            assert r.status_code == 201
            oid = r.json()["order_id"]
            if idx % 3 == 0:
                # Chủ shop từ chối đơn -> hoàn kho
                rs = requests.patch(
                    f"{base_url}/orders/{oid}/status",
                    json={"order_status": "Cancelled"},
                    timeout=20,
                )
                assert rs.status_code == 200
            elif method == "COD":
                # Chủ shop giao thành công đơn COD -> tự chốt Paid
                rs = requests.patch(
                    f"{base_url}/orders/{oid}/status",
                    json={"order_status": "Completed"},
                    timeout=20,
                )
                assert rs.status_code == 200

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(burst_worker, range(8)))

        # Kiểm chứng định luật bảo toàn tồn kho trên mọi sản phẩm!
        all_orders = sheets_db.get_all_orders()
        current_products = {p["product_id"]: p["stock_quantity"] for p in sheets_db.get_all_products()}
        for pid, init_qty in initial_stocks.items():
            consumed = sum(
                sum(int(i["qty"]) for i in o["items"] if i["id"] == pid)
                for o in all_orders
                if o["order_status"] != "Cancelled"
            )
            expected_stock = init_qty - consumed
            assert current_products[pid] == expected_stock, (
                f"Lệch kho {pid}: thực tế={current_products[pid]}, kỳ vọng={expected_stock}"
            )
        print(
            f"[PASS] TEST 8 (Burst 8 luồng hỗn hợp Đặt/Duyệt/Hủy): Bảo toàn tồn kho khớp 100% -> {current_products}"
        )

        print("=" * 74)
        print("TẤT CẢ 8 BÀI STRESS TEST ĐỀU ĐẠT 100% — KHÔNG CÒN LỖI!")
        print("=" * 74)
    finally:
        server.should_exit = True
        server_thread.join(timeout=3)
        ws_patch.stop()
        sheets_db.invalidate_sheets_cache()


if __name__ == "__main__":
    run_stress_suite()
