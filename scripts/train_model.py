import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_validate 
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT_DIR / "data/train_fraud.csv"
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
DEFAULT_THRESHOLD = (0.3,0.6)

def load_and_inspect(csv_path: Path) -> pd.DataFrame:
    data = pd.read_csv(csv_path)
    print(f"The data has {data.shape[0]} rows and {data.shape[1]} columns")
    print(f"Total missing value: {data.isna().sum().sum()}")
    assert data.isna().sum().sum() == 0, "The data has missing values"
    print(f"is_fraud 1/0 ratio:\n {data['is_fraud'].value_counts(normalize=True)}")
    X = data[FEATURE_NAMES]
    y = data['is_fraud']
    return X,y

def build_candiate_models(seed: int = 42) -> dict:
    models : dict = {}
    models["logistic_regression"] = Pipeline([
        ("scaler", StandardScaler()),
        ("model", LogisticRegression(max_iter=1000,random_state=seed)),
    ])
    models["random_forest"] = RandomForestClassifier(n_estimators=120, max_depth=8, random_state=seed)
    models["gradient_boosting"] = GradientBoostingClassifier(n_estimators=120,max_depth=3,learning_rate=0.08, random_state=seed)
    return models

X, y = load_and_inspect(DATA_PATH)
X_train, X_test, y_train, y_test = train_test_split(X,y,test_size=0.2,random_state=42, stratify=y)

def compare_models_cv(models: dict, X_train , y_train, seed: int = 42):
    cv = StratifiedKFold(n_splits=5,shuffle=True, random_state=seed)
    scorings = ["roc_auc", "recall", "precision", "neg_log_loss"]
    for name, model in models.items():
        print(f"Model name:{name}")
        res = cross_validate (estimator=model, X=X_train, y=y_train, cv=cv, scoring=scorings, return_train_score=True)
        train_roc_auc = res["train_roc_auc"].mean()
        roc_auc_mean = res["test_roc_auc"].mean()
        recall_mean = res["test_recall"].mean()
        precision_mean = res["test_precision"].mean()
        neg_log_loss_mean = -res["test_neg_log_loss"].mean()
        print(f"ROC_AUC(TRAIN): {train_roc_auc}\nROC_AUC: {roc_auc_mean}\nRECALL: {recall_mean}\nPRECISION: {precision_mean}\nNEG_LOG_LOSS: {neg_log_loss_mean}\n")

compare_models_cv(build_candiate_models(), X_train,y_train)
