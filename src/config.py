import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent

load_dotenv(ROOT_DIR / ".env", override=True)

# --- Gemini AI ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

# --- VietQR (img.vietqr.io) ---
VIETQR_BANK_ID = os.getenv("VIETQR_BANK_ID", "MB").strip()
VIETQR_ACCOUNT_NO = os.getenv("VIETQR_ACCOUNT_NO", "0123456789").strip()
VIETQR_ACCOUNT_NAME = os.getenv("VIETQR_ACCOUNT_NAME", "MOMO DEMO SHOP").strip()
VIETQR_TEMPLATE = os.getenv("VIETQR_TEMPLATE", "compact2").strip()

# --- Google Sheets (Mock DB của Dev B) ---
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "1y8Q9ItvLavCFTJ2LsyGs6DqZ1d4Q-oo-Hy1Lr5a1-aM").strip()
CREDS_PATH = Path(os.getenv("GOOGLE_CREDS_PATH", str(ROOT_DIR / "credentials.json")))

MODEL_PATH = ROOT_DIR / "models" / "fraud_model.pkl"

# --- Auth (Admin & Token ký số) ---
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123").strip()
AUTH_SECRET = os.getenv("AUTH_SECRET", "momo-demo-dev-secret-change-me").strip()
DEFAULT_DEMO_PASSWORD = os.getenv("DEFAULT_DEMO_PASSWORD", "123456").strip()
TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", str(12 * 3600)))