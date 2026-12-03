import base64
import hashlib
import hmac
import json
import os
import threading
import time
from fastapi import APIRouter, Depends, Header, HTTPException
import gspread

from src.config import (
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    AUTH_SECRET,
    DEFAULT_DEMO_PASSWORD,
    TOKEN_TTL_SECONDS,
)
from src.db.sheets import create_customer_account, find_customer_with_auth
from src.schemas import AuthResponse, LoginRequest, RegisterRequest

router = APIRouter(prefix="/auth", tags=["Authentication"])

# shortcut: process-level lock prevents duplicate phone registration on single worker, move to DB constraint if multi-worker
REGISTER_LOCK = threading.Lock()
PBKDF2_ITERATIONS = 120_000


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return bool(DEFAULT_DEMO_PASSWORD) and hmac.compare_digest(password, DEFAULT_DEMO_PASSWORD)
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2":
        return False
    try:
        salt_bytes = bytes.fromhex(parts[1])
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PBKDF2_ITERATIONS,
    ).hex()
    return hmac.compare_digest(candidate, parts[2])


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_access_token(
    sub: str,
    role: str,
    name: str,
    city: str = "",
    ttl_seconds: int = TOKEN_TTL_SECONDS,
) -> str:
    payload = {
        "sub": sub,
        "role": role,
        "name": name,
        "city": city,
        "exp": int(time.time()) + ttl_seconds,
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = _b64url_encode(hmac.new(AUTH_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_access_token(token: str) -> dict:
    parts = (token or "").strip().split(".")
    if len(parts) != 2:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.")
    body, sig = parts
    expected_sig = _b64url_encode(
        hmac.new(AUTH_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Chữ ký phiên đăng nhập không hợp lệ.")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=401, detail="Dữ liệu phiên đăng nhập bị hỏng.") from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.")
    if payload.get("role") not in ("admin", "customer") or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Thông tin quyền truy cập không hợp lệ.")
    return payload


def get_current_principal(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập để tiếp tục.")
    raw_token = authorization.split(" ", 1)[1].strip()
    return decode_access_token(raw_token)


def require_admin(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Chỉ tài khoản Admin mới có quyền truy cập chức năng này.")
    return principal


def require_customer(principal: dict = Depends(get_current_principal)) -> dict:
    if principal.get("role") != "customer":
        raise HTTPException(status_code=403, detail="Chỉ tài khoản khách hàng mới có thể sử dụng khung chat này.")
    return principal


@router.post("/login", response_model=AuthResponse)
def post_login(payload: LoginRequest) -> AuthResponse:
    identifier = payload.identifier.strip()
    password = payload.password

    if identifier == ADMIN_USERNAME:
        if not ADMIN_PASSWORD or not hmac.compare_digest(password, ADMIN_PASSWORD):
            raise HTTPException(status_code=401, detail="Sai tài khoản hoặc mật khẩu.")
        token = create_access_token(sub=ADMIN_USERNAME, role="admin", name="Quản trị viên")
        return AuthResponse(
            token=token,
            role="admin",
            user={"username": ADMIN_USERNAME, "name": "Quản trị viên"},
        )

    try:
        customer = find_customer_with_auth(identifier)
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Không thể kết nối dữ liệu khách hàng trên Google Sheets.") from exc

    if customer is None or not verify_password(password, str(customer.get("password_hash", ""))):
        raise HTTPException(status_code=401, detail="Sai số điện thoại hoặc mật khẩu.")

    phone = str(customer["customer_phone"]).strip()
    name = str(customer.get("customer_name", "")).strip() or phone
    city = str(customer.get("default_city", "")).strip()
    token = create_access_token(sub=phone, role="customer", name=name, city=city)
    return AuthResponse(
        token=token,
        role="customer",
        user={
            "customer_phone": phone,
            "customer_name": name,
            "default_city": city,
        },
    )


@router.post("/register", status_code=201, response_model=AuthResponse)
def post_register(payload: RegisterRequest) -> AuthResponse:
    phone = payload.customer_phone.strip()
    name = payload.customer_name.strip()
    city = payload.default_city.strip()
    if not name or not city:
        raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ họ tên và tỉnh/thành phố.")

    pw_hash = hash_password(payload.password)
    with REGISTER_LOCK:
        try:
            existing = find_customer_with_auth(phone)
            if existing is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Số điện thoại này đã tồn tại trên hệ thống, vui lòng chuyển sang đăng nhập.",
                )
            create_customer_account(phone=phone, name=name, city=city, password_hash=pw_hash)
        except HTTPException:
            raise
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            raise HTTPException(status_code=503, detail="Không thể lưu tài khoản mới lên Google Sheets.") from exc

    token = create_access_token(sub=phone, role="customer", name=name, city=city)
    return AuthResponse(
        token=token,
        role="customer",
        user={
            "customer_phone": phone,
            "customer_name": name,
            "default_city": city,
        },
    )


@router.get("/me")
def get_me(principal: dict = Depends(get_current_principal)) -> dict:
    if principal["role"] == "admin":
        return {
            "role": "admin",
            "user": {"username": principal["sub"], "name": principal.get("name", "Quản trị viên")},
        }
    return {
        "role": "customer",
        "user": {
            "customer_phone": principal["sub"],
            "customer_name": principal.get("name", principal["sub"]),
            "default_city": principal.get("city", ""),
        },
    }
