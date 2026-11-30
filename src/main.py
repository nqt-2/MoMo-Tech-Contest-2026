from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import os
from src.db.sheets import get_all_products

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

