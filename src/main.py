from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import gspread
from src.db.sheets import (
    find_customer,
    get_all_customers,
    get_all_products,
)
from src.routers import chat, dashboard, orders

app = FastAPI(title="MoMo Agentic AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(orders.router)
app.include_router(chat.router)
app.include_router(dashboard.router)


@app.get("/health")
def check_health() -> dict:
    return {"status": "ok"}


@app.get("/")
def get_root() -> dict:
    return {"msg": "Hello Son"}


@app.get("/products")
def get_products() -> list[dict]:
    try:
        return get_all_products()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read products from Google Sheets") from exc


@app.get("/customers")
def get_customers() -> list[dict]:
    try:
        return get_all_customers()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read customers from Google Sheets") from exc


@app.get("/customers/{phone_number}")
def get_customer_by_phone(phone_number: str) -> dict:
    try:
        target = find_customer(phone_number)
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read customers from Google Sheets") from exc
    if not target:
        raise HTTPException(status_code=404, detail="Phone Number Not Found")
    return target
