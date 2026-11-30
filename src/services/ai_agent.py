from copy import deepcopy
from datetime import datetime
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.db.sheets import PRODUCTS as DEFAULT_PRODUCTS
from src.schemas import ChatResponse, VietQRData
from src.services.vietqr import generate_vietqr

# --- 1. Kho hàng & Đơn hàng tạm trong RAM (giúp Dev A test độc lập 100%) ---
MOCK_PRODUCTS: list[dict[str, Any]] = deepcopy(DEFAULT_PRODUCTS)
MOCK_ORDERS: list[dict[str, Any]] = []

# Lưu phiên hội thoại Gemini theo session_id và dữ liệu VietQR/Order sinh ra ở lượt chat hiện tại
SESSIONS: dict[str, Any] = {}
SESSION_ARTIFACTS: dict[str, dict[str, Any]] = {}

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
   - Số điện thoại (`customer_phone`, 10 chữ số)
   - Tỉnh/Thành phố giao hàng (`delivery_city`, chuẩn hóa ngắn gọn như: TP.HCM, Hà Nội, Đà Nẵng, Cần Thơ, Hải Phòng...)
   - Địa chỉ chi tiết (`delivery_address`)
   - Phương thức thanh toán (`payment_method`: chỉ chọn "MoMo" hoặc "COD")
5. Nếu khách chọn thanh toán "MoMo" và hàm `tao_don_hang` trả về thành công, hãy thông báo mã đơn hàng, tổng tiền chính xác từ kết quả hàm, và hướng dẫn khách quét mã VietQR hiển thị ngay bên dưới khung chat để hoàn tất.
6. Không được đánh giá hay nói với khách về điểm rủi ro (risk_score). Luôn giữ thái độ chuyên nghiệp với mọi khách hàng.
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
        kw = keyword.strip().lower()
        if not kw:
            matched = MOCK_PRODUCTS
        else:
            matched = [
                p
                for p in MOCK_PRODUCTS
                if kw in p["product_id"].lower()
                or kw in p["product_name"].lower()
                or kw in p["category"].lower()
                or kw in p["description"].lower()
            ]
            # Nếu tìm từ khóa quá hẹp không khớp, trả về toàn bộ danh sách để AI vẫn thấy hàng gợi ý
            if not matched:
                return {
                    "note": f"Không tìm thấy từ khóa '{keyword}', dưới đây là toàn bộ sản phẩm của shop.",
                    "products": MOCK_PRODUCTS,
                }

        return {"total_found": len(matched), "products": matched}

    def tao_don_hang(
        customer_phone: str,
        customer_name: str,
        delivery_city: str,
        delivery_address: str,
        payment_method: str,
        items: list[OrderItemTool],
    ) -> dict[str, Any]:
        """
        Tạo đơn hàng mới sau khi khách đã cung cấp đủ thông tin nhận hàng và thanh toán.
        `payment_method` bắt buộc là "MoMo" hoặc "COD".
        `items` là danh sách sản phẩm gồm `product_id` (VD: "P001") và `qty` (số lượng > 0).
        """
        method = "MoMo" if payment_method.strip().lower() == "momo" else "COD"
        if not items:
            return {"success": False, "error": "Giỏ hàng trống, cần ít nhất 1 sản phẩm."}

        order_items_detail = []
        total_amount = 0
        total_qty = 0

        # Kiểm tra mã sản phẩm, tồn kho và TỰ TÍNH TIỀN bằng Python (chống AI nhẩm sai)
        for raw_item in items:
            pid = (
                raw_item.product_id
                if hasattr(raw_item, "product_id")
                else raw_item["product_id"]
            ).strip().upper()
            qty = int(raw_item.qty if hasattr(raw_item, "qty") else raw_item["qty"])

            product = next((p for p in MOCK_PRODUCTS if p["product_id"] == pid), None)
            if not product:
                return {"success": False, "error": f"Không tồn tại mã sản phẩm {pid}."}
            if qty <= 0:
                return {"success": False, "error": f"Số lượng sản phẩm {pid} phải lớn hơn 0."}
            if product["stock_quantity"] < qty:
                return {
                    "success": False,
                    "error": (
                        f"Sản phẩm {product['product_name']} ({pid}) hiện chỉ còn "
                        f"{product['stock_quantity']} cái, không đủ số lượng {qty} cái."
                    ),
                }

            order_items_detail.append(
                {
                    "product_id": pid,
                    "product_name": product["product_name"],
                    "qty": qty,
                    "price": product["price"],
                }
            )
            total_amount += product["price"] * qty
            total_qty += qty

        # Trừ tồn kho thực tế trong RAM
        for item in order_items_detail:
            for p in MOCK_PRODUCTS:
                if p["product_id"] == item["product_id"]:
                    p["stock_quantity"] -= item["qty"]

        # Tạo mã đơn hàng theo chuẩn ORD_YYYYMMDD_NNN trong context.md
        now = datetime.now()
        order_id = f"ORD_{now.strftime('%Y%m%d')}_{len(MOCK_ORDERS) + 1:03d}"

        order_summary = {
            "order_id": order_id,
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
            "customer_phone": customer_phone.strip(),
            "customer_name": customer_name.strip(),
            "delivery_city": delivery_city.strip(),
            "delivery_address": delivery_address.strip(),
            "payment_method": method,
            "payment_status": "Pending",
            "order_status": "Pending",
            "total_quantity": total_qty,
            "total_amount": total_amount,
            "items": order_items_detail,
        }
        MOCK_ORDERS.append(order_summary)

        # Nếu khách chọn MoMo -> sinh mã VietQR động và cất vào SESSION_ARTIFACTS
        vietqr_data: VietQRData | None = None
        if method == "MoMo":
            vietqr_data = generate_vietqr(order_id=order_id, amount=total_amount)

        SESSION_ARTIFACTS[session_id] = {
            "order_summary": order_summary,
            "vietqr": vietqr_data,
        }

        return {
            "success": True,
            "order_id": order_id,
            "total_amount": total_amount,
            "payment_method": method,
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
    # Reset artifact đầu mỗi lượt chat để mã QR cũ không bị hiện lại ở câu chat sau
    SESSION_ARTIFACTS[session_id] = {"order_summary": None, "vietqr": None}

    if session_id not in SESSIONS:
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

    response = chat_session.send_message(prompt_text)
    reply_text = (
        response.text
        or "Xin lỗi anh/chị, hệ thống đang bận một chút. Anh/chị nhắn lại giúp em nhé!"
    )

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