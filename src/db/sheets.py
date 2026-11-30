import gspread
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDS_PATH = Path(os.getenv("GOOGLE_CREDS_PATH"))

gc = gspread.service_account(filename=str(CREDS_PATH))
sh = gc.open_by_key(SHEET_ID)
ws_products = sh.worksheet("Products")
ws_orders = sh.worksheet("Orders")
ws_customers = sh.worksheet("Customers")

def get_all_products() ->list[dict]:
    products = ws_products.get_all_records()
    return products

def get_all_orders() -> list[dict]:
    orders = sh.worksheet("Orders").get_all_records(numericise_ignore= [3])
    return orders

def find_customer(phone_number : str) -> str:
    cell = ws_customers.find(phone_number)
    person = ws_customers.cell(cell.row,cell.col+1)
    return person.value

