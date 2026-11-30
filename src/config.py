import os
from pathlib import Path
from dotenv import load_dotenv

# Xác định thư mục gốc dự án (MoMo-Tech-Contest-2026/)
ROOT_DIR = Path(__file__).resolve().parent.parent

# Nạp toàn bộ biến trong file .env vào os.environ
load_dotenv(ROOT_DIR / ".env")

# --- Gemini AI ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

# --- VietQR (img.vietqr.io) ---
VIETQR_BANK_ID = os.getenv("VIETQR_BANK_ID", "MB").strip()
VIETQR_ACCOUNT_NO = os.getenv("VIETQR_ACCOUNT_NO", "0123456789").strip()
VIETQR_ACCOUNT_NAME = os.getenv("VIETQR_ACCOUNT_NAME", "MOMO DEMO SHOP").strip()
VIETQR_TEMPLATE = os.getenv("VIETQR_TEMPLATE", "compact2").strip()

# --- Google Sheets (Mock DB của Dev B) ---
GOOGLE_SHEET_ID = os.getenv(
    "GOOGLE_SHEET_ID", "1y8Q9ItvLavCFTJ2LsyGs6DqZ1d4Q-oo-Hy1Lr5a1-aM"
).strip()
GOOGLE_CREDS_PATH = Path(
    os.getenv("GOOGLE_CREDS_PATH", str(ROOT_DIR / "credentials.json"))
)