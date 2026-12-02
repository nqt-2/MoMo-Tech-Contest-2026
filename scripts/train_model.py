import pandas as pd
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_validate 
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, log_loss, confusion_matrix, classification_report
from typing import Literal
import joblib

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT_DIR / "data/train_fraud.csv"
MODEL_PATH = ROOT_DIR / "models/fraud_model.pkl"
FEATURE_NAMES = [
    "cancel_rate",
    "total_successful_orders",
    "total_cancelled_orders",
    "is_cod",
    "is_different_city",
    "amount_ratio",
    "total_amount",
    "total_quantity",
    "order_hour",]
DEFAULT_THRESHOLDS = (0.3,0.6)
test_personas = {
    "VIP mua MoMo (ky vong Green)": {
        "cancel_rate": 0.0,
        "total_successful_orders": 8,
        "total_cancelled_orders": 0,
        "is_cod": 0,
        "is_different_city": 0,
        "amount_ratio": 0.9,
        "total_amount": 400000,
        "total_quantity": 2,
        "order_hour": 14,
    },
    "Khach moi mua COD don nho (ky vong Green/Yellow)": {
        "cancel_rate": 0.0,
        "total_successful_orders": 0,
        "total_cancelled_orders": 0,
        "is_cod": 1,
        "is_different_city": 0,
        "amount_ratio": 0.8,
        "total_amount": 240000,
        "total_quantity": 1,
        "order_hour": 15,
    },
    "Khach huy nhieu + COD lon + khac tinh + 2h sang (ky vong Red)": {
        "cancel_rate": 0.6,
        "total_successful_orders": 1,
        "total_cancelled_orders": 3,
        "is_cod": 1,
        "is_different_city": 1,
        "amount_ratio": 4.5,
        "total_amount": 1800000,
        "total_quantity": 5,
        "order_hour": 2,
    },
}
def load_and_inspect(csv_path: Path) -> pd.DataFrame:
    data = pd.read_csv(csv_path)
    print(f"The data has {data.shape[0]} rows and {data.shape[1]} columns")
    print(f"Total missing value: {data.isna().sum().sum()}")
    assert data.isna().sum().sum() == 0, "The data has missing values"
    print(f"is_fraud 1/0 ratio:\n {data['is_fraud'].value_counts(normalize=True)}")
    X = data[FEATURE_NAMES]
    y = data['is_fraud']
    return X,y

def build_candidate_models(seed: int = 42) -> dict:
    models : dict = {}
    models["logistic_regression"] = Pipeline([
        ("scaler", StandardScaler()),
        ("model", LogisticRegression(max_iter=1000,random_state=seed)),
    ])
    models["random_forest"] = RandomForestClassifier(n_estimators=120, max_depth=6, random_state=seed)
    models["gradient_boosting"] = GradientBoostingClassifier(n_estimators=120,max_depth=3,learning_rate=0.05, random_state=seed)
    return models

def compare_models_cv(models: dict, X_train , y_train, seed: int = 42) -> tuple:
    cv = StratifiedKFold(n_splits=5,shuffle=True, random_state=seed)
    scorings = ["roc_auc", "recall", "precision", "neg_log_loss"]
    best_model: tuple = ()
    best_roc_auc = 0
    for name, model in models.items():
        print(f"Model name:{name}")
        res = cross_validate (estimator=model, X=X_train, y=y_train, cv=cv, scoring=scorings, return_train_score=True)
        train_roc_auc = res["train_roc_auc"].mean()
        roc_auc_mean = res["test_roc_auc"].mean()
        recall_mean = res["test_recall"].mean()
        precision_mean = res["test_precision"].mean()
        train_neg_log_loss = -res["train_neg_log_loss"].mean()
        neg_log_loss_mean = -res["test_neg_log_loss"].mean()
        print(f"ROC_AUC(TRAIN): {train_roc_auc}\nROC_AUC: {roc_auc_mean}\nRECALL: {recall_mean}\nPRECISION: {precision_mean}\nNEG_LOG_LOSS (TRAIN): {train_neg_log_loss}\nNEG_LOG_LOSS: {neg_log_loss_mean}\n")
        if(roc_auc_mean > best_roc_auc):
            best_roc_auc = roc_auc_mean
            best_model = (name,models[name])
    return best_model

def evaluate_on_test(model, X_test, y_test, thresholds: tuple[float,float]) -> None:
    probs = model.predict_proba(X_test)[:,1]
    preds = (probs >= 0.5).astype(int)
    print(f"ROC_AUC_SCORE: {roc_auc_score(y_test,probs)}")
    print(f"LOG LOSS: {log_loss(y_test,probs)}")
    print(f"Confusion Matrix: \n{confusion_matrix(y_test,preds)}")
    print(f"Classification Report: \n{classification_report(y_test,preds)}")
    t1, t2 = thresholds
    groups = [
    ("Green",  probs < t1),
    ("Yellow", (probs >= t1) & (probs < t2)),
    ("Red",    probs >= t2),
    ]
    for label, mask in groups:
        count = int(mask.sum())
        fraud_rate = y_test[mask].mean() if count > 0 else 0.0
        print(f"{label:6s}: {count:3d} đơn | tỷ lệ bom thật: {fraud_rate:.1%}")

def probs_to_labels(probs: float, thresholds: tuple[float,float]) -> Literal["Green", "Yellow", "Red"]:
    if (probs < thresholds[0]):
        return "Green"
    elif (probs < thresholds[1]):
        return "Yellow"
    else:
        return "Red"

def persona_stress_test(model, customers: dict[dict], thresholds: tuple [float,float]) -> None:
    for name, info in customers.items():
        print(name)
        customer = pd.DataFrame([info], columns=FEATURE_NAMES)
        probs = model.predict_proba(customer)[0,1]
        print(f"Tỉ lệ bom hàng: {probs*100:.3f}%")
        print(probs_to_labels(probs,thresholds))

def save_artifact(model, model_name: str, thresholds: tuple[float,float], out_path: Path) -> None:
    out_path.parent.mkdir(parents = True, exist_ok = True)
    artifact = {
    "pipeline": model,
    "model_name": model_name,
    "feature_names": FEATURE_NAMES,
    "thresholds": thresholds,
    }
    joblib.dump(artifact, out_path)


def main():
    X, y = load_and_inspect(DATA_PATH)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    models = build_candidate_models()
    best_name, best_model = compare_models_cv(models, X_train, y_train)
    best_model.fit(X_train, y_train)
    evaluate_on_test(best_model, X_test, y_test, DEFAULT_THRESHOLDS)
    persona_stress_test(best_model, test_personas, DEFAULT_THRESHOLDS)
    save_artifact(best_model, best_name, DEFAULT_THRESHOLDS, MODEL_PATH)

if __name__ == "__main__":
    main()