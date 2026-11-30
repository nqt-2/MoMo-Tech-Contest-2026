import gspread
from itertools import zip_longest
from pathlib import Path
from dotenv import load_dotenv
from src.config import SHEET_ID, CREDS_PATH
load_dotenv()


gc = gspread.service_account(filename=str(CREDS_PATH))
sh = gc.open_by_key(SHEET_ID)
ws_products = sh.worksheet("Products")
ws_orders = sh.worksheet("Orders")
ws_customers = sh.worksheet("Customers")

def get_all_products() ->list[dict]:
    products = ws_products.get_all_records()
    return products

def get_all_orders() -> list[dict]:
    orders = ws_orders.get_all_records(numericise_ignore= [3])
    return orders

def find_customer(phone_number : str) -> dict:
    cell = ws_customers.find(phone_number)
    if cell: 
        headers = ws_customers.row_values(1)
        row_data = ws_customers.row_values(cell.row)
        row_dict = dict(zip_longest(headers, row_data, fillvalue = "NaN"))
    else:
        raise ValueError("Khong tim thay so dien thoai")
    return row_dict
