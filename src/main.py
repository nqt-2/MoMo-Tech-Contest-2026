from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from src.db.sheets import *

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
    return get_all_products() 

@app.get("/customers/{phone_number}")
def get_customer_by_phone(phone_number: str) -> dict:
    return find_customer(phone_number)