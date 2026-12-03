from datetime import datetime, timedelta
import threading
from fastapi import APIRouter, HTTPException
import gspread
from pydantic import BaseModel, Field

from src.db.sheets import get_all_orders, get_all_products
from src.routers.orders import (
    clear_promo_discounts,
    register_promo_discount,
    remove_promo_discount,
)
from src.schemas import ChatRequest, ChatResponse, PromoMessage
from src.services.ai_agent import (
    chat_with_agent,
    reset_session,
)

router = APIRouter(tags=["Chat & Promotions (Dev A)"])

# Lưu thông báo PR/Re-marketing hiện hành (khớp huy hiệu đơn trên Dashboard B2B, có khóa luồng an toàn)
PROMO_LOCK = threading.RLock()
LATEST_PROMO: PromoMessage | None = None
LATEST_PROMO_EXPIRES_AT: datetime | None = None


class PromoCreateRequest(BaseModel):
    title: str
    content: str
    discount_code: str | None = None
    target_phone: str | None = None
    duration_minutes: int = Field(default=60, gt=0, le=10080)


@router.post("/chat", response_model=ChatResponse)
def post_chat(payload: ChatRequest) -> ChatResponse:
    """API chính để khung chat B2C gửi tin nhắn của khách lên Gemini Agent."""
    try:
        return chat_with_agent(
            session_id=payload.session_id,
            user_message=payload.message,
            customer_phone=payload.customer_phone,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý Gemini AI: {e}")


@router.post("/chat/reset")
def post_reset_chat(session_id: str) -> dict:
    """Xóa bộ nhớ hội thoại của session_id để bắt đầu phiên tư vấn mới."""
    reset_session(session_id)
    return {"status": "reset_ok", "session_id": session_id}


@router.get("/chat/mock-state")
def get_mock_state() -> dict:
    """API tiện ích để kiểm tra tồn kho và các đơn hàng hiện tại trên Google Sheets."""
    try:
        return {"products": get_all_products(), "orders": get_all_orders()}
    except (gspread.exceptions.GSpreadException, OSError) as exc:
        raise HTTPException(status_code=503, detail="Failed to read data from Google Sheets") from exc


@router.post("/promotions/broadcast", response_model=PromoMessage)
def broadcast_promotion(payload: PromoCreateRequest) -> PromoMessage:
    """Trigger phát tin nhắn PR/Re-marketing từ Dashboard B2B kèm thời hạn."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    now = datetime.now()
    expires_at = now + timedelta(minutes=payload.duration_minutes)
    clean_code = payload.discount_code.strip().upper() if payload.discount_code and payload.discount_code.strip() else None
    clean_target = payload.target_phone.strip() if payload.target_phone and payload.target_phone.strip() else None

    promo = PromoMessage(
        promo_id=f"PROMO_{now.strftime('%H%M%S_%f')}",
        title=payload.title,
        content=payload.content,
        discount_code=clean_code,
        target_phone=clean_target,
        created_at=now.strftime("%Y-%m-%d %H:%M:%S"),
        expires_at=expires_at.strftime("%Y-%m-%d %H:%M:%S"),
    )
    with PROMO_LOCK:
        LATEST_PROMO = promo
        LATEST_PROMO_EXPIRES_AT = expires_at
        register_promo_discount(
            clean_code,
            payload.content,
            expires_at=expires_at,
            target_phone=clean_target,
        )
    return promo


@router.post("/promotions/clear")
def clear_promotion() -> dict:
    """Quản lý chủ động tắt chương trình khuyến mãi và vô hiệu hóa các mã đang mở."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    with PROMO_LOCK:
        LATEST_PROMO = None
        LATEST_PROMO_EXPIRES_AT = None
        clear_promo_discounts()
    return {"status": "cleared"}


@router.get("/promotions/latest", response_model=PromoMessage | None)
def get_latest_promotion(phone: str | None = None, admin: bool = False) -> PromoMessage | None:
    """Giao diện Chatbot B2C / Dashboard gọi để kiểm tra khuyến mãi đang còn hiệu lực."""
    global LATEST_PROMO, LATEST_PROMO_EXPIRES_AT
    clean_phone = (phone or "").strip() or None
    with PROMO_LOCK:
        if LATEST_PROMO is None:
            return None
        if LATEST_PROMO_EXPIRES_AT is not None and datetime.now() > LATEST_PROMO_EXPIRES_AT:
            # Chỉ gỡ mã giảm giá của đợt vừa hết hạn, không xóa nhầm các mã còn hạn khách đang chốt dở
            remove_promo_discount(LATEST_PROMO.discount_code)
            LATEST_PROMO = None
            LATEST_PROMO_EXPIRES_AT = None
            return None
        if not admin and LATEST_PROMO.target_phone and LATEST_PROMO.target_phone != clean_phone:
            return None
        return LATEST_PROMO