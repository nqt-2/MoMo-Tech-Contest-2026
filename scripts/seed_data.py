import csv
import json
import math
import os
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ML_CSV_PATH = DATA_DIR / "train_fraud.csv"
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "1y8Q9ItvLavCFTJ2LsyGs6DqZ1d4Q-oo-Hy1Lr5a1-aM")
CREDS_PATH = Path(os.getenv("GOOGLE_CREDS_PATH", ROOT_DIR / "credentials.json"))

PRODUCTS = [
    {"product_id": "P001", "product_name": "Áo Thun Basic Cotton Trắng", "category": "Áo", "price": 220000, "stock_quantity": 25, "description": "Cotton 2 chiều 250gsm, form rộng unisex, màu trắng, size M (50-62kg) L (63-75kg) XL (76-88kg)."},
    {"product_id": "P002", "product_name": "Áo Thun Graphic Street Đen", "category": "Áo", "price": 280000, "stock_quantity": 0, "description": "Cotton 100% in lụa nổi mặt lưng, form boxy, màu đen, size M/L/XL."},
    {"product_id": "P003", "product_name": "Áo Polo Pique Xanh Navy", "category": "Áo", "price": 340000, "stock_quantity": 18, "description": "Vải cá sấu thoáng mát ít nhăn, cổ dệt bo đứng form, size M/L/XL."},
    {"product_id": "P004", "product_name": "Áo Hoodie Nỉ Bông Xám Tiêu", "category": "Áo", "price": 490000, "stock_quantity": 2, "description": "Nỉ bông dày 380gsm giữ ấm tốt, mũ 2 lớp, form oversize, size M/L/XL."},
    {"product_id": "P005", "product_name": "Áo Sơ Mi Oxford Kem", "category": "Áo", "price": 360000, "stock_quantity": 14, "description": "Vải Oxford mềm đứng form, phù hợp đi học và công sở, màu kem, size M/L/XL."},
    {"product_id": "P006", "product_name": "Quần Jeans Ống Suông Xanh Nhạt", "category": "Quần", "price": 480000, "stock_quantity": 16, "description": "Denim 13oz không co giãn, cạp cao tôn dáng, wash xanh nhạt, size 28-32."},
    {"product_id": "P007", "product_name": "Quần Cargo Túi Hộp Rêu", "category": "Quần", "price": 450000, "stock_quantity": 0, "description": "Kaki dày dặn, 6 túi hộp, dây rút ống tiện lợi, màu xanh rêu, size M/L/XL."},
    {"product_id": "P008", "product_name": "Quần Tây Ống Rộng Đen", "category": "Quần", "price": 420000, "stock_quantity": 20, "description": "Vải tuyết mưa rủ nhẹ không nhăn, xếp ly trước, màu đen, size S/M/L/XL."},
    {"product_id": "P009", "product_name": "Quần Short Kaki Be", "category": "Quần", "price": 260000, "stock_quantity": 22, "description": "Kaki cotton co giãn nhẹ, dài trên gối, lưng thun dây rút, màu be, size M/L/XL."},
    {"product_id": "P010", "product_name": "Chân Váy Xếp Ly Ngắn Đen", "category": "Váy", "price": 310000, "stock_quantity": 2, "description": "Vải kaki mềm có quần bảo hộ bên trong, cạp cao, màu đen, size S/M/L."},
    {"product_id": "P011", "product_name": "Nón Lưỡi Trai Logo Thêu Đen", "category": "Phụ kiện", "price": 180000, "stock_quantity": 30, "description": "Kaki cotton form mềm, thêu logo nổi mặt trước, khóa kim loại chỉnh size."},
    {"product_id": "P012", "product_name": "Túi Tote Canvas Đựng Laptop", "category": "Phụ kiện", "price": 195000, "stock_quantity": 24, "description": "Canvas dày 14oz có khóa kéo và ngăn phụ, đựng vừa laptop 15.6 inch, màu kem."},
]

PERSONAS = [
    {"phone": "0901111111", "name": "Nguyễn Minh Anh", "city": "TP.HCM", "address": "123 Nguyễn Huệ, Q1, TP.HCM", "type": "vip"},
    {"phone": "0902222222", "name": "Trần Quốc Bảo", "city": "TP.HCM", "address": "45 Lê Văn Sỹ, Q3, TP.HCM", "type": "vip"},
    {"phone": "0913333333", "name": "Lê Thảo Vy", "city": "Hà Nội", "address": "88 Kim Mã, Ba Đình, Hà Nội", "type": "vip"},
    {"phone": "0984444444", "name": "Phạm Gia Huy", "city": "Đà Nẵng", "address": "19 Nguyễn Văn Linh, Hải Châu, Đà Nẵng", "type": "vip"},
    {"phone": "0935555555", "name": "Võ Ngọc Hân", "city": "TP.HCM", "address": "210 Phan Xích Long, Phú Nhuận, TP.HCM", "type": "vip"},
    {"phone": "0976666666", "name": "Đặng Đức Anh", "city": "Hà Nội", "address": "52 Cầu Giấy, Cầu Giấy, Hà Nội", "type": "vip"},
    {"phone": "0381234567", "name": "Hoàng Khánh Linh", "city": "TP.HCM", "address": "77 Cộng Hòa, Tân Bình, TP.HCM", "type": "normal"},
    {"phone": "0392345678", "name": "Bùi Tuấn Kiệt", "city": "Cần Thơ", "address": "14 Đường 30/4, Ninh Kiều, Cần Thơ", "type": "normal"},
    {"phone": "0863456789", "name": "Đỗ Mai Phương", "city": "Hải Phòng", "address": "61 Lạch Tray, Ngô Quyền, Hải Phòng", "type": "normal"},
    {"phone": "0774567890", "name": "Ngô Thanh Tùng", "city": "TP.HCM", "address": "302 Võ Văn Ngân, Thủ Đức, TP.HCM", "type": "normal"},
    {"phone": "0909999999", "name": "Lý Văn Hoàng", "city": "TP.HCM", "address": "18 Quốc Lộ 1A, Bình Tân, TP.HCM", "type": "risky"},
    {"phone": "0908888888", "name": "Trịnh Minh Quân", "city": "Hà Nội", "address": "95 Giải Phóng, Hoàng Mai, Hà Nội", "type": "risky"},
]

OTHER_CITIES = ["Hà Nội", "Đà Nẵng", "Cần Thơ", "Hải Phòng", "Bình Dương", "Đồng Nai"]


def generate_orders(n_orders=30):
    in_stock = [p for p in PRODUCTS if p["stock_quantity"] > 0]
    now = datetime.now()
    orders = []

    risky_customers = [p for p in PERSONAS if p["type"] == "risky"]
    order_customers = (
        risky_customers * 3
        + [random.choice(PERSONAS) for _ in range(n_orders - len(risky_customers) * 3 - 2)]
        + risky_customers
    )

    for i, customer in enumerate(order_customers, start=1):
        days_ago = int((n_orders - i) * 14 / n_orders)
        order_time = now - timedelta(days=days_ago, hours=random.randint(1, 20), minutes=random.randint(0, 59))
        timestamp = order_time.strftime("%Y-%m-%d %H:%M:%S")

        picked = random.sample(in_stock, k=random.randint(1, 3))
        items = [
            {
                "id": p["product_id"],
                "name": p["product_name"],
                "qty": random.randint(1, 2),
                "price": p["price"],
            }
            for p in picked
        ]
        total_qty = sum(item["qty"] for item in items)
        total_amt = sum(item["qty"] * item["price"] for item in items)
        is_recent = i > n_orders - 6

        if customer["type"] == "vip":
            city = customer["city"]
            method, payment_status, paid = "MoMo", "Paid", total_amt
            order_status = "Confirmed" if is_recent else "Completed"
            risk_score = "Green"
        elif customer["type"] == "risky":
            city = random.choice([c for c in OTHER_CITIES if c != customer["city"]])
            method, payment_status, paid = "COD", "Pending", 0
            order_status = "Pending" if is_recent else "Cancelled"
            risk_score = "Red"
        else:
            city = customer["city"]
            method = random.choice(["MoMo", "COD"])
            order_status = "Pending" if is_recent else random.choice(["Completed", "Completed", "Cancelled"])
            payment_status = "Paid" if (method == "MoMo" or order_status == "Completed") else "Pending"
            paid = total_amt if payment_status == "Paid" else 0
            risk_score = "Yellow" if (method == "COD" and total_amt >= 600000) else "Green"

        orders.append({
            "order_id": f"ORD_{order_time.strftime('%Y%m%d')}_{i:03d}",
            "timestamp": timestamp,
            "customer_phone": customer["phone"],
            "items_json": json.dumps(items, ensure_ascii=False),
            "delivery_city": city,
            "delivery_address": customer["address"],
            "total_quantity": total_qty,
            "total_amount": total_amt,
            "paid_amount": paid,
            "payment_method": method,
            "payment_status": payment_status,
            "order_status": order_status,
            "risk_score": risk_score,
            "recipient_name": customer["name"],
        })

    momo_paid = [o for o in orders if o["payment_method"] == "MoMo" and o["payment_status"] == "Paid"]
    for order in momo_paid[-2:]:
        order["paid_amount"] = max(0, order["total_amount"] - 50000)
        order["payment_status"] = "Mismatch"

    return orders


def build_customers(orders):
    by_phone = defaultdict(list)
    for order in orders:
        by_phone[order["customer_phone"]].append(order)

    customers = []
    for persona in PERSONAS:
        history = by_phone[persona["phone"]]
        success = sum(1 for o in history if o["order_status"] == "Completed")
        cancelled = sum(1 for o in history if o["order_status"] == "Cancelled")
        aov = round(sum(o["total_amount"] for o in history) / len(history)) if history else 0
        default_city = (
            Counter(o["delivery_city"] for o in history).most_common(1)[0][0]
            if history
            else persona["city"]
        )

        customers.append({
            "customer_phone": persona["phone"],
            "customer_name": persona["name"],
            "default_city": default_city,
            "total_successful_orders": success,
            "total_cancelled_orders": cancelled,
            "average_order_value": aov,
        })
    return customers


def generate_ml_dataset(n_samples=1500):
    header = [
        "cancel_rate",
        "total_successful_orders",
        "total_cancelled_orders",
        "is_cod",
        "is_different_city",
        "amount_ratio",
        "total_amount",
        "total_quantity",
        "order_hour",
        "is_fraud",
    ]
    rows = []

    for _ in range(n_samples):
        success = random.randint(0, 12)
        cancelled = random.choices([0, 1, 2, 3, 4, 5], weights=[50, 18, 12, 8, 7, 5])[0]
        aov = random.randint(200000, 800000) if (success + cancelled) > 0 else 0
        total_amt = random.randint(150000, 2500000)
        total_qty = random.randint(1, 8)
        is_cod = random.choice([0, 1])
        is_diff_city = random.choices([0, 1], weights=[75, 25])[0]
        order_hour = random.randint(0, 23)

        cancel_rate = round(cancelled / (success + cancelled + 1), 4)
        amount_ratio = round(total_amt / max(aov, 300000), 4)

        logit = (
            -4.2
            + 4.5 * cancel_rate
            + 1.8 * is_cod
            + 1.0 * is_diff_city
            + 0.45 * min(amount_ratio, 5.0)
            + 0.25 * (total_qty >= 5)
            + 0.5 * (order_hour <= 4)
            + random.gauss(0, 0.7)
        )
        prob = 1 / (1 + math.exp(-logit))
        is_fraud = 1 if random.random() < prob else 0

        rows.append([
            cancel_rate,
            success,
            cancelled,
            is_cod,
            is_diff_city,
            amount_ratio,
            total_amt,
            total_qty,
            order_hour,
            is_fraud,
        ])

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with ML_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)

    return rows


def self_check(orders, customers, ml_rows):
    for o in orders:
        items = json.loads(o["items_json"])
        assert o["total_quantity"] == sum(i["qty"] for i in items)
        assert o["total_amount"] == sum(i["qty"] * i["price"] for i in items)
        assert len(o["customer_phone"]) == 10 and o["customer_phone"].startswith("0")

    assert sum(c["total_successful_orders"] for c in customers) == sum(o["order_status"] == "Completed" for o in orders)
    assert sum(c["total_cancelled_orders"] for c in customers) == sum(o["order_status"] == "Cancelled" for o in orders)
    assert sum(o["payment_status"] == "Mismatch" for o in orders) >= 2
    assert sum(o["risk_score"] == "Red" and o["order_status"] == "Pending" for o in orders) >= 2

    fraud_ratio = sum(row[-1] for row in ml_rows) / len(ml_rows)
    assert len(ml_rows) == 1500 and 0.20 < fraud_ratio < 0.50


def push_to_gsheets(orders, customers):
    import gspread

    gc = gspread.service_account(filename=str(CREDS_PATH))
    sh = gc.open_by_key(SHEET_ID)

    for tab, records in [("Products", PRODUCTS), ("Orders", orders), ("Customers", customers)]:
        ws = sh.worksheet(tab)
        ws.batch_clear(["A2:Z1000"])
        headers = [list(records[0].keys())] if records else []
        rows = [list(record.values()) for record in records]
        ws.update(range_name="A1", values=headers + rows, value_input_option="RAW")


def main():
    random.seed(42)
    orders = generate_orders(n_orders=30)
    customers = build_customers(orders)
    ml_rows = generate_ml_dataset(n_samples=1500)
    self_check(orders, customers, ml_rows)

    print(f"OK: {len(PRODUCTS)} products, {len(orders)} orders, {len(customers)} customers")
    print(f"OK: {len(ml_rows)} ML rows -> {ML_CSV_PATH}")

    if CREDS_PATH.exists():
        push_to_gsheets(orders, customers)
        print(f"OK: Đã đẩy dữ liệu lên Google Sheet ({SHEET_ID})")
    else:
        print(f"Chưa tìm thấy {CREDS_PATH.name} — mới sinh xong data local.")


if __name__ == "__main__":
    main()
