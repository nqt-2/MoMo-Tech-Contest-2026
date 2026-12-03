import os
from pathlib import Path
import gspread

ROOT_DIR = Path(__file__).resolve().parent.parent
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "1y8Q9ItvLavCFTJ2LsyGs6DqZ1d4Q-oo-Hy1Lr5a1-aM")
CREDS_PATH = Path(os.getenv("GOOGLE_CREDS_PATH", ROOT_DIR / "credentials.json"))

HEADERS = {
    "Orders": [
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
    ],
    "Customers": [
        "customer_phone",
        "customer_name",
        "default_city",
        "total_successful_orders",
        "total_cancelled_orders",
        "average_order_value",
    ],
}


def main():
    if not CREDS_PATH.exists():
        print(f"Chưa tìm thấy {CREDS_PATH.name}")
        return

    sh = gspread.service_account(filename=str(CREDS_PATH)).open_by_key(SHEET_ID)
    for tab, header in HEADERS.items():
        ws = sh.worksheet(tab)
        ws.batch_clear(["A2:Z1000"])
        ws.update(range_name="A1", values=[header], value_input_option="RAW")

    print(f"OK: Đã reset rỗng Orders và Customers trên Google Sheet ({SHEET_ID})")


if __name__ == "__main__":
    main()
