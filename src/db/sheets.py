import copy
from functools import lru_cache
import json
import threading
import time
import gspread
from src.config import SHEET_ID, CREDS_PATH
CACHE_TTL_SECONDS = 4.0
_SHEETS_LOCK = threading.RLock()
_CACHE: dict[str, tuple[float, list[dict]]] = {}

ORDER_COLUMNS = [
    "order_id",
    "timestamp",
    "customer_phone",
    "items_json",
    "delivery_city",
    "delivery_address",
    "total_quantity",
    "total_amount",
    "paid_amount",
    "payment_method",
    "payment_status",
    "order_status",
    "risk_score",
    "recipient_name",
]


@lru_cache(maxsize=1)
def _worksheets():
    gc = gspread.service_account(filename=str(CREDS_PATH))
    sh = gc.open_by_key(SHEET_ID)
    ws_products, ws_orders, ws_customers = (
        sh.worksheet("Products"),
        sh.worksheet("Orders"),
        sh.worksheet("Customers"),
    )
    # Tự động bổ sung header recipient_name ở cột N nếu sheet cũ chỉ có 13 cột A..M
    order_headers = ws_orders.row_values(1)
    if order_headers and "recipient_name" not in order_headers:
        ws_orders.update(range_name="N1", values=[["recipient_name"]], value_input_option="RAW")
    return ws_products, ws_orders, ws_customers


def safe_int(value: object, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return default


def _cached_read(key: str, loader) -> list[dict]:
    now = time.monotonic()
    cached = _CACHE.get(key)
    if cached is not None and (now - cached[0]) < CACHE_TTL_SECONDS:
        return copy.deepcopy(cached[1])
    with _SHEETS_LOCK:
        now = time.monotonic()
        cached = _CACHE.get(key)
        if cached is not None and (now - cached[0]) < CACHE_TTL_SECONDS:
            return copy.deepcopy(cached[1])
        rows = loader()
        _CACHE[key] = (time.monotonic(), rows)
        return copy.deepcopy(rows)


def get_all_products() -> list[dict]:
    def _load() -> list[dict]:
        ws_products, _, _ = _worksheets()
        result: list[dict] = []
        for row_num, p in enumerate(ws_products.get_all_records(), start=2):
            if not str(p.get("product_id", "")).strip():
                continue
            p["_row_num"] = row_num
            p["price"] = safe_int(p.get("price"))
            p["stock_quantity"] = safe_int(p.get("stock_quantity"))
            result.append(p)
        return result

    return _cached_read("products", _load)


def get_all_orders() -> list[dict]:
    def _load() -> list[dict]:
        _, ws_orders, _ = _worksheets()
        result: list[dict] = []
        for row_num, order in enumerate(ws_orders.get_all_records(numericise_ignore=[3]), start=2):
            if not str(order.get("order_id", "")).strip():
                continue
            raw_items = str(order.pop("items_json", "")).strip()
            try:
                parsed = json.loads(raw_items) if raw_items else []
                order["items"] = parsed if isinstance(parsed, list) else []
            except json.JSONDecodeError:
                order["items"] = []
            order["_row_num"] = row_num
            order["total_quantity"] = safe_int(order.get("total_quantity"))
            order["total_amount"] = safe_int(order.get("total_amount"))
            order["paid_amount"] = safe_int(order.get("paid_amount"))
            order["recipient_name"] = str(order.get("recipient_name", "")).strip()
            result.append(order)
        return result

    return _cached_read("orders", _load)


def get_all_customers() -> list[dict]:
    def _load() -> list[dict]:
        _, _, ws_customers = _worksheets()
        result: list[dict] = []
        for row_num, c in enumerate(ws_customers.get_all_records(numericise_ignore=[1]), start=2):
            phone = str(c.get("customer_phone", "")).strip()
            if not phone:
                continue
            c["_row_num"] = row_num
            c["customer_phone"] = phone
            c["total_successful_orders"] = safe_int(c.get("total_successful_orders"))
            c["total_cancelled_orders"] = safe_int(c.get("total_cancelled_orders"))
            c["average_order_value"] = safe_int(c.get("average_order_value"))
            result.append(c)
        return result

    return _cached_read("customers", _load)


def find_customer(phone_number: str) -> dict | None:
    for customer in get_all_customers():
        if str(customer.get("customer_phone", "")) == phone_number:
            return customer
    return None


def next_order_id(date_str: str) -> str:
    with _SHEETS_LOCK:
        _, ws_orders, _ = _worksheets()
        order_ids = ws_orders.col_values(1)[1:]
    prefix = f"ORD_{date_str}_"
    max_seq = 0
    for oid in order_ids:
        if oid.startswith(prefix):
            suffix = oid[len(prefix):]
            if suffix.isdigit():
                max_seq = max(max_seq, int(suffix))
    return f"{prefix}{max_seq + 1:03d}"


def append_order(order_row: dict) -> None:
    values = [order_row.get(col, "") for col in ORDER_COLUMNS]
    with _SHEETS_LOCK:
        _, ws_orders, _ = _worksheets()
        ws_orders.append_row(values, value_input_option="RAW", table_range="A1")
        _CACHE.pop("orders", None)


def update_product_stocks(updates: list[tuple[int, int]]) -> None:
    body = [{"range": f"E{row}", "values": [[stock]]} for row, stock in updates]
    with _SHEETS_LOCK:
        ws_products, _, _ = _worksheets()
        ws_products.batch_update(body, value_input_option="RAW")
        _CACHE.pop("products", None)


def update_order_payment(row_num: int, paid_amount: int, payment_status: str) -> None:
    body = [
        {"range": f"I{row_num}", "values": [[paid_amount]]},
        {"range": f"K{row_num}", "values": [[payment_status]]},
    ]
    with _SHEETS_LOCK:
        _, ws_orders, _ = _worksheets()
        ws_orders.batch_update(body, value_input_option="RAW")
        _CACHE.pop("orders", None)


def update_order_status(row_num: int, order_status: str) -> None:
    body = [
        {"range": f"L{row_num}", "values": [[order_status]]}
    ]
    with _SHEETS_LOCK:
        _, ws_orders, _ = _worksheets()
        ws_orders.batch_update(body, value_input_option="RAW")
        _CACHE.pop("orders", None)


def append_customer_if_new(phone: str, name: str, city: str) -> None:
    if find_customer(phone) is not None:
        return
    with _SHEETS_LOCK:
        _, _, ws_customers = _worksheets()
        ws_customers.append_row([phone, name, city, 0, 0, 0], value_input_option="RAW", table_range="A1")
        _CACHE.pop("customers", None)


def update_customer_stats(
    phone: str,
    successful_orders: int,
    cancelled_orders: int,
    average_order_value: int,
) -> None:
    for idx, customer in enumerate(get_all_customers(), start=2):
        if str(customer["customer_phone"]) == phone:
            row_num = customer.get("_row_num", idx)
            with _SHEETS_LOCK:
                _, _, ws_customers = _worksheets()
                ws_customers.batch_update(
                    [{
                        "range": f"D{row_num}:F{row_num}",
                        "values": [[successful_orders, cancelled_orders, average_order_value]],
                    }],
                    value_input_option="RAW",
                )
                _CACHE.pop("customers", None)
            return
