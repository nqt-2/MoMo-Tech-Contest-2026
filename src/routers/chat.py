from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
import gspread
from pydantic import BaseModel, Field

from src.db.sheets import get_all_orders, get_all_products
from src.routers.auth import get_current_principal, require_admin, require_customer
from src.routers.orders import clear_promo_discounts, register_promo_discount
from src.schemas import ChatRequest, ChatResponse, PromoMessage
from src.services.ai_agent import (
    SESSION_PHONES,
    chat_with_agent,
    reset_session,
)

router = APIRouter(tags=["Chat & Promotions (Dev A)"])

# Lưu thông báo PR/Re-marketing mới nhất (mặc định không có khuyến mãi)
LATEST_PROMO: PromoMessage | None = None
LATEST_PROMO_EXPIRES_AT: datetime | None = None


class PromoCreateRequest(BaseModel):
    title: str
    content: str
    discount_code: str | None = None
    target_phone: str | None = None
    duration_minutes: int = Field(default=60, gt=0, le=10080)


@router.post("/chat", response_model=ChatResponse)
def post_chat(
    payload: ChatRequest,
    principal: dict = Depends(require_customer),
) -> ChatResponse:
    """API chính để khung chat B2C gửi tin nhắn của khách lên Gemini Agent."""
    logged_in_phone = principal["sub"]
    owner_phone = SESSION_PHONES.get(payload.session_id)
    if owner_phone and owner_phone != logged_in_phone:
        raise HTTPException(status_code=403, detail="Phiên hội thoại không thuộc tài khoản đang đăng nhập.")
    try:
        return chat_with_agent(
            session_id=payload.session_id,
            user_message=payload.message,
            customer_phone=logged_in_phone,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý Gemini AI: {e}")


@router.post("/chat/reset")
def post_reset_chat(
    session_id: str,
    principal: dict = Depends(require_customer),
) -> dict:
    """Xóa bộ nhớ hội thoại của session_id để bắt đầu phiên tư vấn mới."""
    owner_phone = SESSION_PHONES.get(session_id)
    if owner_phone and owner_phone != principal["sub"]:
        raise HTTPException(status_code=403, detail="Không thể đặt lại phiên hội thoại của khách khác.")
    reset_session(session_id)
    return {"status": "reset_ok", "session_id": session_id}


@router.get("/chat/mock-state", dependencies=[Depends(require_admin)])
def get_mock_state() -> dict:
    """API tiện ích để kiểm tra tồn kho và các đơn hàng hiện tại trên Google Sheets."""
    try:
        return {"products": get_all_products(), "orders": get_all_orders()}
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read data from Google Sheets") from exc


@router.post("/promotions/broadcast", response_model=PromoMessage, dependencies=[Depends(require_admin)])
def broadcast_promotion(payload: PromoCreateRequest) -> PromoMessage:
    """Trigger phát tin nhắn PR/Re-marketing từ Dashboard B2B kèm thời hạn."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    now = datetime.now()
    expires_at = now + timedelta(minutes=payload.duration_minutes)
    clean_code = payload.discount_code.strip().upper() if payload.discount_code and payload.discount_code.strip() else None

    LATEST_PROMO = PromoMessage(
        promo_id=f"PROMO_{now.strftime('%H%M%S_%f')}",
        title=payload.title,
        content=payload.content,
        discount_code=clean_code,
        target_phone=payload.target_phone,
        created_at=now.strftime("%Y-%m-%d %H:%M:%S"),
        expires_at=expires_at.strftime("%Y-%m-%d %H:%M:%S"),
    )
    LATEST_PROMO_EXPIRES_AT = expires_at
    register_promo_discount(
        clean_code,
        payload.content,
        expires_at=expires_at,
        target_phone=payload.target_phone,
    )
    return LATEST_PROMO


@router.post("/promotions/clear", dependencies=[Depends(require_admin)])
def clear_promotion() -> dict:
    """Quản lý chủ động tắt chương trình khuyến mãi và vô hiệu hóa các mã đang mở."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    LATEST_PROMO = None
    LATEST_PROMO_EXPIRES_AT = None
    clear_promo_discounts()
    return {"status": "cleared"}


@router.get("/promotions/latest", response_model=PromoMessage | None)
def get_latest_promotion(
    phone: str | None = None,
    principal: dict = Depends(get_current_principal),
) -> PromoMessage | None:
    """Giao diện Chatbot B2C / Dashboard gọi để kiểm tra khuyến mãi đang còn hiệu lực."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    if LATEST_PROMO is None:
        return None
    if LATEST_PROMO_EXPIRES_AT is not None and datetime.now() > LATEST_PROMO_EXPIRES_AT:
        LATEST_PROMO = None
        LATEST_PROMO_EXPIRES_AT = None
        clear_promo_discounts()
        return None
    is_admin = principal["role"] == "admin"
    effective_phone = phone if is_admin else principal["sub"]
    if not is_admin and LATEST_PROMO.target_phone and LATEST_PROMO.target_phone != effective_phone:
        return None
    return LATEST_PROMO