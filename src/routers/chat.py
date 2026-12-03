from datetime import datetime
from fastapi import APIRouter, HTTPException
import gspread
from pydantic import BaseModel

from src.db.sheets import get_all_orders, get_all_products
from src.routers.orders import register_promo_discount
from src.schemas import ChatRequest, ChatResponse, PromoMessage
from src.services.ai_agent import (
    chat_with_agent,
    reset_session,
)

router = APIRouter(tags=["Chat & Promotions (Dev A)"])

# Lưu thông báo PR/Re-marketing mới nhất
LATEST_PROMO: PromoMessage | None = None


class PromoCreateRequest(BaseModel):
    title: str
    content: str
    discount_code: str | None = None
    target_phone: str | None = None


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
    """Trigger phát tin nhắn PR/Re-marketing (từ Dashboard B2B hoặc nút test)."""
    global LATEST_PROMO
    now = datetime.now()
    LATEST_PROMO = PromoMessage(
        promo_id=f"PROMO_{now.strftime('%H%M%S')}",
        title=payload.title,
        content=payload.content,
        discount_code=payload.discount_code,
        target_phone=payload.target_phone,
        created_at=now.strftime("%Y-%m-%d %H:%M:%S"),
    )
    register_promo_discount(payload.discount_code, payload.content)
    return LATEST_PROMO


@router.get("/promotions/latest", response_model=PromoMessage | None)
def get_latest_promotion(phone: str | None = None) -> PromoMessage | None:
    """Giao diện Chatbot B2C gọi định kỳ để kiểm tra và bật popup khuyến mãi mới."""
    if LATEST_PROMO is None:
        return None
    if LATEST_PROMO.target_phone and LATEST_PROMO.target_phone != phone:
        return None
    return LATEST_PROMO