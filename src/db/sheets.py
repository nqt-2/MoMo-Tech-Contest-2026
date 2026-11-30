import gspread
from src.config import SHEET_ID, CREDS_PATH

gc = gspread.service_account(filename=str(CREDS_PATH))
sh = gc.open_by_key(SHEET_ID)
ws_products = sh.worksheet("Products")
ws_orders = sh.worksheet("Orders")
ws_customers = sh.worksheet("Customers")

def get_all_products() ->list[dict]:
    products = ws_products.get_all_records()
    return products

def get_all_orders() -> list[dict]:
    orders = ws_orders.get_all_records(numericise_ignore = [3])
    return orders

def get_all_customers() -> list[dict]:
    customers = ws_customers.get_all_records(numericise_ignore=[1])
    return customers

def find_customer(phone_number : str) -> dict | None:
    customers = get_all_customers()
    for i in customers:
        if(i["customer_phone"] == phone_number):
            return i
    else:
        return None
