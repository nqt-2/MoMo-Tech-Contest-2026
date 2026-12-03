from collections import defaultdict
import threading
from typing import Any

from fastapi import HTTPException
from google import genai
from google.genai import types
import gspread
from pydantic import BaseModel, ValidationError

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.db.sheets import get_all_products
from src.routers.orders import create_order
from src.schemas import ChatResponse, OrderCreate, VietQRData
from src.services.vietqr import generate_vietqr

# Lưu phiên hội thoại Gemini theo session_id và dữ liệu VietQR/Order sinh ra ở lượt chat hiện tại
MAX_SESSIONS = 200
SESSIONS: dict[str, Any] = {}
SESSION_ARTIFACTS: dict[str, dict[str, Any]] = {}
SESSION_LOCKS: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

# --- 2. System Prompt (Định hình nhân vật + Luật chống ảo giác) ---
SYSTEM_PROMPT = """
Bạn là Trợ lý AI bán hàng thời trang của MoMo Demo Shop.
Phong cách giao tiếp: Thân thiện, lịch sự, xưng "em" và gọi khách là "anh/chị", trả lời ngắn gọn, rõ ràng bằng tiếng Việt.

QUY TẮC BẮT BUỘC (KHÔNG ĐƯỢC VI PHẠM):
1. LUÔN gọi hàm `kiem_tra_ton_kho` trước khi báo giá, tư vấn sản phẩm hoặc xác nhận còn hàng. Tuyệt đối KHÔNG tự bịa sản phẩm, giá bán hay số lượng tồn kho.
2. Nếu sản phẩm khách hỏi đã HẾT HÀNG (stock_quantity = 0), hãy xin lỗi ngắn gọn và CHỦ ĐỘNG gợi ý 1-2 sản phẩm khác cùng phân loại (category) đang còn hàng.
3. Nếu khách đặt số lượng lớn hơn tồn kho thực tế, hãy báo rõ số lượng còn lại và hỏi khách có muốn giảm số lượng không.
4. Trước khi gọi hàm `tao_don_hang`, BẮT BUỘC phải thu thập và xác nhận đủ 5 thông tin từ khách:
   - Họ tên khách hàng (`customer_name`)
   - Số điện thoại (`customer_phone`, đúng 10 chữ số bắt đầu bằng số 0). Nếu đầu tin nhắn đã có dòng `[SĐT khách đang dùng trên khung chat: ...]`, hãy dùng sẵn SĐT đó để xác nhận lại với khách thay vì bắt khách gõ lại từ đầu.
   - Tỉnh/Thành phố giao hàng (`delivery_city`, chuẩn hóa ngắn gọn như: TP.HCM, Hà Nội, Đà Nẵng, Cần Thơ, Hải Phòng...)
   - Địa chỉ chi tiết (`delivery_address`)
   - Phương thức thanh toán (`payment_method`: chỉ chọn "MoMo" hoặc "COD")
5. Nếu khách dùng mã giảm giá (VD: `MOMO20` giảm 20% cho đơn thanh toán `MoMo`), hãy truyền đúng mã vào tham số `discount_code` của `tao_don_hang`. Tuyệt đối KHÔNG tự tính nhẩm tiền giảm — chỉ báo số tiền thực tế từ kết quả `tao_don_hang` trả về.
6. Nếu khách chọn thanh toán "MoMo" và hàm `tao_don_hang` trả về thành công, hãy thông báo mã đơn hàng, tổng tiền chính xác từ kết quả hàm, và hướng dẫn khách quét mã VietQR hiển thị ngay bên dưới khung chat để hoàn tất.
7. Không được đánh giá hay nói với khách về điểm rủi ro (risk_score). Luôn giữ thái độ chuyên nghiệp với mọi khách hàng.
8. Phạm vi hỗ trợ: Chỉ tư vấn mua sắm, sản phẩm, khuyến mãi và đặt hàng tại MoMo Demo Shop. Nếu khách hỏi nội dung ngoài lề, hãy từ chối khéo và dẫn dắt lại về sản phẩm của shop.
""".strip()


# --- 3. Khuôn dữ liệu món hàng mà Gemini truyền vào hàm tao_don_hang ---
class OrderItemTool(BaseModel):
    product_id: str
    qty: int


_CLIENT: genai.Client | None = None


def _get_client() -> genai.Client:
    global _CLIENT
    if _CLIENT is None:
        if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
            raise ValueError(
                "Chưa cấu hình GEMINI_API_KEY trong file .env. Hãy dán key thật và lưu lại nhé!"
            )
        _CLIENT = genai.Client(api_key=GEMINI_API_KEY)
    return _CLIENT


def _build_tools(session_id: str):
    """Khởi tạo bộ 2 hàm (tools) gắn riêng với session_id hiện tại."""

    def kiem_tra_ton_kho(keyword: str = "") -> dict[str, Any]:
        """
        Tra cứu danh sách sản phẩm, giá bán, mô tả và số lượng tồn kho thực tế của shop.
        Truyền `keyword` (tên sản phẩm, mã như P001, hoặc phân loại như Áo/Quần/Váy/Phụ kiện)
        hoặc để rỗng `""` để lấy toàn bộ danh sách sản phẩm.
        """
        try:
            products = get_all_products()
        except (gspread.exceptions.GSpreadException, OSError) as exc:
            return {"error": f"Không thể đọc dữ liệu kho hàng từ Google Sheets: {exc}"}

        kw = keyword.strip().lower()
        if not kw:
            matched = products
        else:
            matched = [
                p
                for p in products
                if kw in str(p["product_id"]).lower()
                or kw in str(p["product_name"]).lower()
                or kw in str(p["category"]).lower()
                or kw in str(p["description"]).lower()
            ]
            # Nếu tìm từ khóa quá hẹp không khớp, trả về toàn bộ danh sách để AI vẫn thấy hàng gợi ý
            if not matched:
                return {
                    "note": f"Không tìm thấy từ khóa '{keyword}', dưới đây là toàn bộ sản phẩm của shop.",
                    "products": products,
                }

        return {"total_found": len(matched), "products": matched}

    def tao_don_hang(
        customer_phone: str,
        customer_name: str,
        delivery_city: str,
        delivery_address: str,
        payment_method: str,
        items: list[OrderItemTool],
        discount_code: str = "",
    ) -> dict[str, Any]:
        """
        Tạo đơn hàng mới sau khi khách đã cung cấp đủ thông tin nhận hàng và thanh toán.
        `payment_method` bắt buộc là "MoMo" hoặc "COD".
        `items` là danh sách sản phẩm gồm `product_id` (VD: "P001") và `qty` (số lượng > 0).
        `discount_code` là mã giảm giá khách cung cấp (VD: "MOMO20"), để trống nếu không có.
        """
        # Không tạo trùng đơn nếu Gemini gọi hàm tao_don_hang 2 lần trong cùng 1 lượt chat
        existing_order = SESSION_ARTIFACTS.get(session_id, {}).get("order_summary")
        if existing_order is not None:
            return {
                "success": True,
                "order_id": existing_order["order_id"],
                "subtotal_amount": existing_order["subtotal_amount"],
                "discount_code": existing_order["discount_code"],
                "discount_amount": existing_order["discount_amount"],
                "total_amount": existing_order["total_amount"],
                "payment_method": existing_order["payment_method"],
                "has_vietqr": SESSION_ARTIFACTS[session_id].get("vietqr") is not None,
                "message": "Đơn hàng đã được tạo trong lượt này, không tạo trùng.",
            }

        raw_method = payment_method.strip()
        normalized_method = (
            "MoMo"
            if raw_method.lower() == "momo"
            else "COD"
            if raw_method.lower() == "cod"
            else raw_method
        )
        raw_items = [
            {
                "product_id": str(
                    i.product_id if hasattr(i, "product_id") else i.get("product_id", "")
                ).strip().upper(),
                "qty": i.qty if hasattr(i, "qty") else i.get("qty", 0),
            }
            for i in (items or [])
        ]

        try:
            order_req = OrderCreate(
                customer_phone=customer_phone.strip(),
                customer_name=customer_name.strip(),
                delivery_city=delivery_city.strip(),
                delivery_address=delivery_address.strip(),
                payment_method=normalized_method,
                items=raw_items,
                discount_code=discount_code.strip() or None,
            )
        except ValidationError as exc:
            return {"success": False, "error": f"Dữ liệu đơn hàng không hợp lệ: {exc}"}

        try:
            order_summary = create_order(order_req)
        except HTTPException as exc:
            return {"success": False, "error": str(exc.detail)}

        vietqr_data: VietQRData | None = None
        if order_req.payment_method == "MoMo" and order_summary["total_amount"] > 0:
            try:
                vietqr_data = generate_vietqr(
                    order_id=order_summary["order_id"],
                    amount=order_summary["total_amount"],
                )
            except ValueError:
                vietqr_data = None

        SESSION_ARTIFACTS[session_id] = {
            "order_summary": order_summary,
            "vietqr": vietqr_data,
        }

        return {
            "success": True,
            "order_id": order_summary["order_id"],
            "subtotal_amount": order_summary["subtotal_amount"],
            "discount_code": order_summary["discount_code"],
            "discount_amount": order_summary["discount_amount"],
            "total_amount": order_summary["total_amount"],
            "payment_method": order_summary["payment_method"],
            "has_vietqr": vietqr_data is not None,
            "message": "Đã tạo đơn hàng thành công!",
        }

    return [kiem_tra_ton_kho, tao_don_hang]


def chat_with_agent(
    session_id: str,
    user_message: str,
    customer_phone: str | None = None,
) -> ChatResponse:
    """Xử lý 1 lượt tin nhắn của khách và trả về câu trả lời kèm VietQR (nếu vừa chốt đơn)."""
    with SESSION_LOCKS[session_id]:
        # Reset artifact đầu mỗi lượt chat để mã QR cũ không bị hiện lại ở câu chat sau
        SESSION_ARTIFACTS[session_id] = {"order_summary": None, "vietqr": None}

        if session_id not in SESSIONS:
            if len(SESSIONS) >= MAX_SESSIONS:
                oldest_id = next(iter(SESSIONS))
                SESSIONS.pop(oldest_id, None)
                SESSION_ARTIFACTS.pop(oldest_id, None)
                SESSION_LOCKS.pop(oldest_id, None)

            client = _get_client()
            tools = _build_tools(session_id)
            SESSIONS[session_id] = client.chats.create(
                model=GEMINI_MODEL,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.3,
                    tools=tools,
                ),
            )

        chat_session = SESSIONS[session_id]

        prompt_text = user_message
        if customer_phone:
            prompt_text = f"[SĐT khách đang dùng trên khung chat: {customer_phone}]\n{user_message}"

        try:
            response = chat_session.send_message(prompt_text)
            reply_text = response.text or ""
        except Exception:
            # Nếu đơn đã lưu vào Sheets mà Gemini lỗi ở bước sinh câu trả lời cuối, vẫn trả biên lai cho khách
            saved_order = SESSION_ARTIFACTS.get(session_id, {}).get("order_summary")
            if saved_order is None:
                raise
            reply_text = (
                f"Em đã tạo thành công đơn **{saved_order['order_id']}** "
                f"(tổng thanh toán: **{saved_order['total_amount']:,}đ**)."
            )

        if not reply_text:
            reply_text = "Xin lỗi anh/chị, hệ thống đang bận một chút. Anh/chị nhắn lại giúp em nhé!"

        artifacts = SESSION_ARTIFACTS.get(session_id, {})
        return ChatResponse(
            session_id=session_id,
            reply=reply_text,
            vietqr=artifacts.get("vietqr"),
            order_summary=artifacts.get("order_summary"),
        )


def reset_session(session_id: str) -> None:
    """Xóa lịch sử chat của một session để test hoặc demo lại từ đầu."""
    SESSIONS.pop(session_id, None)
    SESSION_ARTIFACTS.pop(session_id, None)
    SESSION_LOCKS.pop(session_id, None)