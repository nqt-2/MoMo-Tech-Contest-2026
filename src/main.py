from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
import gspread

from src.config import ROOT_DIR
from src.db.sheets import (
    find_customer,
    get_all_customers,
    get_all_products,
)
from src.routers import auth, chat, dashboard, orders
from src.routers.auth import get_current_principal, require_admin

app = FastAPI(title="MoMo Agentic AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(orders.router)
app.include_router(chat.router)
app.include_router(dashboard.router)


@app.get("/health")
def check_health() -> dict:
    return {"status": "ok"}


@app.get("/")
def get_root() -> RedirectResponse:
    return RedirectResponse(url="/login/")


@app.get("/products")
def get_products() -> list[dict]:
    try:
        return get_all_products()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read products from Google Sheets") from exc


@app.get("/customers", dependencies=[Depends(require_admin)])
def get_customers() -> list[dict]:
    try:
        return get_all_customers()
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read customers from Google Sheets") from exc


@app.get("/customers/{phone_number}")
def get_customer_by_phone(
    phone_number: str,
    principal: dict = Depends(get_current_principal),
) -> dict:
    if principal["role"] == "customer" and principal["sub"] != phone_number:
        raise HTTPException(status_code=403, detail="Không có quyền xem thông tin khách hàng khác.")
    try:
        target = find_customer(phone_number)
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read customers from Google Sheets") from exc
    if not target:
        raise HTTPException(status_code=404, detail="Phone Number Not Found")
    return target


FRONTEND_DIR = ROOT_DIR / "frontend"
app.mount(
    "/login",
    StaticFiles(directory=str(FRONTEND_DIR / "login"), html=True, check_dir=False),
    name="login-ui",
)
app.mount(
    "/customer",
    StaticFiles(directory=str(FRONTEND_DIR / "customer"), html=True, check_dir=False),
    name="customer-ui",
)
app.mount(
    "/dashboard",
    StaticFiles(directory=str(FRONTEND_DIR / "dashboard"), html=True, check_dir=False),
    name="dashboard-ui",
)
