from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import os

from src.db.sheets import get_all_products

ROOT_DIR = Path(__file__).resolve().parent.parent
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "1y8Q9ItvLavCFTJ2LsyGs6DqZ1d4Q-oo-Hy1Lr5a1-aM")
CREDS_PATH = Path(os.getenv("GOOGLE_CREDS_PATH", ROOT_DIR / "credentials.json"))

app = FastAPI()

app.add_middleware(CORSMiddleware,
                   allow_origins= ["*"],
                   allow_methods= ["*"],
                   allow_headers = ["*"])


@app.get("/health")
def check_health() -> dict:
    return {"status": "ok"}

@app.get("/")
def get_root() -> dict:
    return {"msg":"Hello Son"}


@app.get("/products")
def get_products() -> list[dict]:
    products = get_all_products()
    return products

