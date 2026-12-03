from datetime import datetime
from functools import lru_cache
from pathlib import Path
import joblib
import pandas as pd
from src.config import MODEL_PATH
from src.db.sheets import safe_int

CITY_ALIASES = {
    "tphcm": "tp.hcm",
    "tp hcm": "tp.hcm",
    "tp. hcm": "tp.hcm",
    "hcm": "tp.hcm",
    "ho chi minh": "tp.hcm",
    "hồ chí minh": "tp.hcm",
    "tp hồ chí minh": "tp.hcm",
    "tp. hồ chí minh": "tp.hcm",
    "thành phố hồ chí minh": "tp.hcm",
    "sài gòn": "tp.hcm",
    "saigon": "tp.hcm",
    "hn": "hà nội",
    "ha noi": "hà nội",
    "tp hà nội": "hà nội",
    "thành phố hà nội": "hà nội",
    "da nang": "đà nẵng",
    "tp đà nẵng": "đà nẵng",
    "can tho": "cần thơ",
    "tp cần thơ": "cần thơ",
    "hai phong": "hải phòng",
    "tp hải phòng": "hải phòng",
}


def normalize_city(city: str) -> str:
    cleaned = " ".join(str(city or "").strip().lower().split())
    return CITY_ALIASES.get(cleaned, cleaned)


@lru_cache(maxsize=1)
def load_risk_artifact(model_path: Path) -> dict:
    try:
        model = joblib.load(model_path)
    except FileNotFoundError:
        print("Chưa tìm thấy models/fraud_model.pkl. Hãy chạy 'python -m scripts.train_model' trước")
        raise
    return model


def extract_features(payment_method: str, delivery_city: str, total_amount: int, total_quantity: int, customer: dict | None, order_time: datetime):
    if customer:
        total_successfull_orders = safe_int(customer.get("total_successful_orders"))
        total_cancelled_orders = safe_int(customer.get("total_cancelled_orders"))
        aov = safe_int(customer.get("average_order_value"))
        default_city = str(customer.get("default_city", "")).strip()
    else:
        total_successfull_orders = 0
        total_cancelled_orders = 0
        aov = 0
        default_city = ""
    cancel_rate = round(total_cancelled_orders / (total_successfull_orders + total_cancelled_orders + 1), 4)
    is_cod = 1 if payment_method == "COD" else 0
    norm_default = normalize_city(default_city)
    norm_delivery = normalize_city(delivery_city)
    is_different_city = 1 if (norm_default and norm_delivery != norm_default) else 0
    amount_ratio = round(total_amount / max(aov, 300000), 4)
    order_hour = order_time.hour
    features: dict = {
        "cancel_rate": cancel_rate,
        "total_successful_orders": total_successfull_orders,
        "total_cancelled_orders": total_cancelled_orders,
        "is_cod": is_cod,
        "is_different_city": is_different_city,
        "amount_ratio": amount_ratio,
        "total_amount": total_amount,
        "total_quantity": total_quantity,
        "order_hour": order_hour,
    }
    return features


def predict_risks(payment_method: str, delivery_city: str, total_amount: int, total_quantity: int, customer: dict | None, order_time: datetime) -> tuple[str, float]:
    features = extract_features(payment_method, delivery_city, total_amount, total_quantity, customer, order_time)
    try:
        artifact = load_risk_artifact(MODEL_PATH)
    except Exception:
        if payment_method == "COD" and (features["cancel_rate"] >= 0.4 or total_amount >= 1500000):
            return ("Red", 0.75)
        if payment_method == "COD" and total_amount >= 600000:
            return ("Yellow", 0.40)
        return ("Green", 0.10)

    row_df = pd.DataFrame([features], columns=artifact["feature_names"])
    prob = float(artifact["pipeline"].predict_proba(row_df)[0, 1])
    t1, t2 = artifact["thresholds"]
    label = "Green" if prob < t1 else "Yellow" if prob < t2 else "Red"
    return (label, round(prob, 4))
