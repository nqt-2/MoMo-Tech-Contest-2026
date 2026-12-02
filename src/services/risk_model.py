from functools import lru_cache
from pathlib import Path
import joblib
from datetime import datetime
import pandas as pd
from src.config import MODEL_PATH
@lru_cache(maxsize=1)
def load_risk_artifact(model_path: Path) -> dict:
    try:
        model = joblib.load(model_path)
    except FileNotFoundError:
        print("Chưa tìm thấy models/fraud_models.pkl. Hãy chạy 'python -u scripts/train_model.py' trước")
        raise
    return model

def extract_features(payment_method: str, delivery_city: str, total_amount: int, total_quantity: int, customer: dict | None, order_time: datetime ):
    if customer:
        total_successfull_orders = int(customer['total_successful_orders'])
        total_cancelled_orders = int(customer['total_cancelled_orders'])
        aov = int(customer['average_order_value'])
        default_city = str(customer['default_city']).strip()
    else:
        total_successfull_orders = 0
        total_cancelled_orders = 0
        aov = 0
        default_city = ""
    cancel_rate = round(total_cancelled_orders / (total_successfull_orders + total_cancelled_orders + 1), 4)
    is_cod = 1 if payment_method == "COD" else 0
    is_different_city = 1 if (default_city and delivery_city.strip().lower() != default_city.lower()) else 0
    amount_ratio = round(total_amount / max(aov, 300000), 4)
    order_hour = order_time.hour
    features : dict = {
        "cancel_rate": cancel_rate,
        "total_successful_orders" : total_successfull_orders,
        "total_cancelled_orders" : total_cancelled_orders,
        "is_cod": is_cod,
        "is_different_city": is_different_city,
        "amount_ratio": amount_ratio,
        "total_amount": total_amount,
        "total_quantity": total_quantity,
        "order_hour": order_hour
    }
    return features

def predict_risks(payment_method: str, delivery_city: str, total_amount: int, total_quantity: int, customer: dict | None, order_time: datetime) -> tuple[str,float]:
    artifact = load_risk_artifact(MODEL_PATH)
    features = extract_features(payment_method,delivery_city,total_amount,total_quantity,customer,order_time)
    row_df = pd.DataFrame([features], columns=artifact["feature_names"])
    prob = float(artifact["pipeline"].predict_proba(row_df)[0, 1])
    t1, t2 = artifact["thresholds"]
    label = "Green" if prob < t1 else "Yellow" if prob < t2 else "Red"
    return (label, round(prob, 4))
