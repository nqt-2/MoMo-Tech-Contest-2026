from collections import defaultdict
import threading
from typing import Any

from fastapi import HTTPException
from google import genai
from google.genai import types
import gspread
from pydantic import BaseModel, ValidationError

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.db.sheets import find_customer, get_all_products
from src.routers.orders import (
    cancel_pending_momo_order,
    create_order,
    validate_discount_code,
)
from src.schemas import ChatResponse, OrderCreate, VietQRData
from src.services.vietqr import generate_vietqr

# Lưu phiên hội thoại Gemini theo session_id và dữ liệu VietQR/Order sinh ra ở lượt chat hiện tại
MAX_SESSIONS = 200
_STATE_LOCK = threading.Lock()
_CLIENT_LOCK = threading.Lock()
SESSIONS: dict[str, Any] = {}
SESSION_ARTIFACTS: dict[str, dict[str, Any]] = {}
SESSION_PHONES: dict[str, str | None] = {}
ACTIVE_MOMO_ORDERS: dict[str, str] = {}
SESSION_LOCKS: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def _get_session_lock(session_id: str) -> threading.Lock:
    with _STATE_LOCK:
        return SESSION_LOCKS[session_id]

# --- 2. System Prompt (Định hình nhân vật + Luật chống ảo giác) ---
SYSTEM_PROMPT = """
Bạn là Trợ lý AI bán hàng thời trang của MoMo Demo Shop.
Phong cách giao tiếp: Thân thiện, lịch sự, xưng "em" và gọi khách là "anh/chị", trả lời ngắn gọn, rõ ràng bằng tiếng Việt.

QUY TẮC BẮT BUỘC (KHÔNG ĐƯỢC VI PHẠM):
1. LUÔN gọi hàm `kiem_tra_ton_kho` trước khi báo giá, tư vấn sản phẩm hoặc xác nhận còn hàng. Tuyệt đối KHÔNG tự bịa sản phẩm, giá bán hay số lượng tồn kho.
2. Nếu sản phẩm khách hỏi đã HẾT HÀNG (stock_quantity = 0), hãy xin lỗi ngắn gọn và CHỦ ĐỘNG gợi ý 1-2 sản phẩm khác cùng phân loại (category) đang còn hàng.
3. Nếu khách đặt số lượng lớn hơn tồn kho thực tế, hãy báo rõ số lượng còn lại và hỏi khách có muốn giảm số lượng không.
4. Trước khi gọi hàm `tao_don_hang`, BẮT BUỘC phải thu thập và xác nhận đủ 5 thông tin từ khách:
   - Họ tên người nhận (`customer_name`):
     + Nếu đầu tin nhắn có `Tên đăng ký của SĐT này: <Tên>`, BẮT BUỘC hỏi xác nhận rõ: anh/chị đặt cho **<Tên>** hay đặt hộ người nhận khác? Mặc định truyền `<Tên>` nếu khách xác nhận đặt cho mình (hoặc không nêu tên khác); nếu khách ghi rõ tên người nhận khác thì truyền đúng tên người nhận đó vào `customer_name`.
     + Nếu đầu tin nhắn chưa có tên đăng ký (khách mới / khách vãng lai), BẮT BUỘC hỏi họ tên người nhận.
   - Số điện thoại (`customer_phone`, đúng 10 chữ số bắt đầu bằng số 0). Nếu đầu tin nhắn đã có dòng `[SĐT khách đang dùng trên khung chat: ...]`, hãy dùng sẵn SĐT đăng ký đó cho đơn hàng (kể cả khi đặt cho tên người nhận khác) và xác nhận lại với khách thay vì bắt khách gõ lại từ đầu.
   - Tỉnh/Thành phố giao hàng (`delivery_city`, chuẩn hóa ngắn gọn như: TP.HCM, Hà Nội, Đà Nẵng, Cần Thơ, Hải Phòng...)
   - Địa chỉ chi tiết (`delivery_address`)
   - Phương thức thanh toán (`payment_method`: chỉ chọn "MoMo" hoặc "COD")
5. Về khuyến mãi / mã giảm giá:
   - Mặc định cửa hàng KHÔNG có chương trình giảm giá nào trừ khi quản lý đang mở chiến dịch khuyến mãi. Tuyệt đối KHÔNG tự gợi ý hay tự bịa mã giảm giá.
   - Nếu khách nói có mã giảm giá nhưng chưa đọc tên mã, BẮT BUỘC yêu cầu khách nhập mã trước.
   - Khi khách cung cấp mã giảm giá, BẮT BUỘC gọi hàm `kiem_tra_ma_giam_gia` để kiểm tra hiệu lực, mức giảm và điều kiện thanh toán trước khi áp vào `tao_don_hang`. Nếu mã không tồn tại, hết hạn hoặc sai điều kiện thì báo rõ cho khách biết. Tuyệt đối KHÔNG tự tính nhẩm tiền giảm.
6. Nếu khách chọn thanh toán "MoMo" và hàm `tao_don_hang` trả về thành công, hãy thông báo mã đơn hàng, tổng tiền chính xác từ kết quả hàm, và hướng dẫn khách quét mã VietQR hiển thị ngay bên dưới khung chat (hiệu lực 5 phút).
7. Hủy / đổi đơn giữa lúc chờ thanh toán:
   - Nếu khách đang có đơn thanh toán "MoMo" chờ quét QR mà muốn đổi sản phẩm/số lượng trong giỏ, đổi ý không mua nữa, hoặc mã QR hết hạn: BẮT BUỘC gọi hàm `huy_don_hang_cho_thanh_toan` để thu hồi đơn cũ và vô hiệu hóa mã VietQR cũ, sau đó tư vấn lại cho khách (hoặc tạo đơn mới nếu khách đã chốt món mới).
   - Không tự động hủy đơn COD hoặc đơn đã thanh toán; với các đơn đó hãy hướng dẫn khách liên hệ quản lý shop để được hỗ trợ.
8. Không được đánh giá hay nói với khách về điểm rủi ro (risk_score). Luôn giữ thái độ chuyên nghiệp với mọi khách hàng.
9. Phạm vi hỗ trợ: Chỉ tư vấn mua sắm, sản phẩm, khuyến mãi và đặt hàng tại MoMo Demo Shop. Nếu khách hỏi nội dung ngoài lề, hãy từ chối khéo và dẫn dắt lại về sản phẩm của shop.
""".strip()


# --- 3. Khuôn dữ liệu món hàng mà Gemini truyền vào hàm tao_don_hang ---
class OrderItemTool(BaseModel):
    product_id: str
    qty: int


_CLIENT: genai.Client | None = None


def _get_client() -> genai.Client:
    global _CLIENT
    if _CLIENT is None:
        with _CLIENT_LOCK:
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

    def kiem_tra_ma_giam_gia(discount_code: str) -> dict[str, Any]:
        """
        Kiểm tra mã giảm giá khách cung cấp có đang hợp lệ, còn thời hạn và điều kiện thanh toán gì không.
        Bắt buộc gọi hàm này khi khách nhập mã giảm giá trước khi tạo đơn hàng.
        """
        return validate_discount_code(
            code=discount_code,
            customer_phone=SESSION_PHONES.get(session_id),
        )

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
        `customer_name` là họ tên người nhận trên đơn hàng (mặc định là tên đăng ký của SĐT nếu khách không chỉ định người nhận khác).
        `payment_method` bắt buộc là "MoMo" hoặc "COD".
        `items` là danh sách sản phẩm gồm `product_id` (VD: "P001") và `qty` (số lượng > 0).
        `discount_code` là mã giảm giá đã kiểm tra hợp lệ, để trống nếu không có.
        """
        # Không tạo trùng đơn nếu Gemini gọi hàm tao_don_hang 2 lần trong cùng 1 lượt chat
        existing_order = SESSION_ARTIFACTS.get(session_id, {}).get("order_summary")
        if existing_order is not None:
            return {
                "success": True,
                "order_id": existing_order["order_id"],
                "recipient_name": existing_order.get("recipient_name", existing_order["customer_name"]),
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

        # Nếu phiên hiện tại còn đơn MoMo cũ chưa thanh toán, tự thu hồi kho trước khi giữ đơn mới
        prev_pending_id = ACTIVE_MOMO_ORDERS.get(session_id)
        auto_cancelled_id: str | None = None
        if prev_pending_id and prev_pending_id != order_summary["order_id"]:
            try:
                cancel_pending_momo_order(prev_pending_id)
                auto_cancelled_id = prev_pending_id
            except HTTPException:
                pass
            if ACTIVE_MOMO_ORDERS.get(session_id) == prev_pending_id:
                ACTIVE_MOMO_ORDERS.pop(session_id, None)

        vietqr_data: VietQRData | None = None
        if order_req.payment_method == "MoMo" and order_summary["total_amount"] > 0:
            try:
                vietqr_data = generate_vietqr(
                    order_id=order_summary["order_id"],
                    amount=order_summary["total_amount"],
                )
            except ValueError:
                vietqr_data = None
            ACTIVE_MOMO_ORDERS[session_id] = order_summary["order_id"]

        artifacts = SESSION_ARTIFACTS.setdefault(session_id, {})
        artifacts["order_summary"] = order_summary
        artifacts["vietqr"] = vietqr_data
        if auto_cancelled_id:
            artifacts["cancelled_order_id"] = auto_cancelled_id

        return {
            "success": True,
            "order_id": order_summary["order_id"],
            "recipient_name": order_summary["recipient_name"],
            "subtotal_amount": order_summary["subtotal_amount"],
            "discount_code": order_summary["discount_code"],
            "discount_amount": order_summary["discount_amount"],
            "total_amount": order_summary["total_amount"],
            "payment_method": order_summary["payment_method"],
            "has_vietqr": vietqr_data is not None,
            "message": "Đã tạo đơn hàng thành công!",
        }

    def huy_don_hang_cho_thanh_toan(order_id: str = "", reason: str = "") -> dict[str, Any]:
        """
        Thu hồi đơn hàng thanh toán MoMo đang chờ quét VietQR và hoàn lại tồn kho
        khi khách muốn đổi sản phẩm trong giỏ, đổi ý không mua nữa hoặc mã QR hết hạn.
        Có thể truyền `order_id` (VD: "ORD_20261203_001") hoặc để trống để lấy đơn MoMo đang chờ của phiên này.
        """
        target_id = order_id.strip() or ACTIVE_MOMO_ORDERS.get(session_id, "")
        if not target_id:
            return {
                "success": False,
                "error": "Không tìm thấy đơn hàng MoMo nào đang chờ thanh toán trong phiên trò chuyện này.",
            }

        try:
            cancel_pending_momo_order(target_id)
        except HTTPException as exc:
            return {"success": False, "error": str(exc.detail)}

        if ACTIVE_MOMO_ORDERS.get(session_id) == target_id:
            ACTIVE_MOMO_ORDERS.pop(session_id, None)

        artifacts = SESSION_ARTIFACTS.setdefault(session_id, {})
        artifacts["cancelled_order_id"] = target_id
        if (artifacts.get("order_summary") or {}).get("order_id") == target_id:
            artifacts["order_summary"] = None
            artifacts["vietqr"] = None

        return {
            "success": True,
            "cancelled_order_id": target_id,
            "reason": reason,
            "message": f"Đã thu hồi đơn {target_id}, vô hiệu hóa mã VietQR và hoàn lại kho thành công.",
        }

    return [
        kiem_tra_ton_kho,
        kiem_tra_ma_giam_gia,
        tao_don_hang,
        huy_don_hang_cho_thanh_toan,
    ]


def chat_with_agent(
    session_id: str,
    user_message: str,
    customer_phone: str | None = None,
) -> ChatResponse:
    """Xử lý 1 lượt tin nhắn của khách và trả về câu trả lời kèm VietQR (nếu vừa chốt đơn)."""
    lock = _get_session_lock(session_id)
    with lock:
        SESSION_PHONES[session_id] = customer_phone
        # Reset artifact đầu mỗi lượt chat để mã QR cũ không bị hiện lại ở câu chat sau
        SESSION_ARTIFACTS[session_id] = {
            "order_summary": None,
            "vietqr": None,
            "cancelled_order_id": None,
        }

        evicted_pending_oid: str | None = None
        if session_id not in SESSIONS:
            with _STATE_LOCK:
                if len(SESSIONS) >= MAX_SESSIONS:
                    victim_id = next(
                        (
                            cid
                            for cid in SESSIONS
                            if cid != session_id and not SESSION_LOCKS[cid].locked()
                        ),
                        None,
                    )
                    if victim_id is not None:
                        SESSIONS.pop(victim_id, None)
                        SESSION_ARTIFACTS.pop(victim_id, None)
                        SESSION_PHONES.pop(victim_id, None)
                        evicted_pending_oid = ACTIVE_MOMO_ORDERS.pop(victim_id, None)
                        SESSION_LOCKS.pop(victim_id, None)

            if evicted_pending_oid:
                try:
                    cancel_pending_momo_order(evicted_pending_oid)
                except Exception:
                    pass

            client = _get_client()
            tools = _build_tools(session_id)
            chat_obj = client.chats.create(
                model=GEMINI_MODEL,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.3,
                    tools=tools,
                ),
            )
            with _STATE_LOCK:
                SESSIONS[session_id] = chat_obj

        chat_session = SESSIONS[session_id]

        prompt_text = user_message
        clean_phone = (customer_phone or "").strip()
        if clean_phone:
            registered_name = ""
            try:
                cust = find_customer(clean_phone)
                if cust:
                    registered_name = str(cust.get("customer_name", "")).strip()
            except (gspread.exceptions.GSpreadException, OSError):
                registered_name = ""

            if registered_name:
                prompt_text = (
                    f"[SĐT khách đang dùng trên khung chat: {clean_phone} | "
                    f"Tên đăng ký của SĐT này: {registered_name}]\n{user_message}"
                )
            else:
                prompt_text = (
                    f"[SĐT khách đang dùng trên khung chat: {clean_phone} | "
                    f"Chưa có tên đăng ký trong hệ thống]\n{user_message}"
                )

        try:
            response = chat_session.send_message(prompt_text)
            reply_text = response.text or ""
        except Exception:
            # Nếu đơn đã lưu vào Sheets mà Gemini lỗi ở bước sinh câu trả lời cuối, vẫn trả biên lai cho khách
            saved_order = SESSION_ARTIFACTS.get(session_id, {}).get("order_summary")
            cancelled_id = SESSION_ARTIFACTS.get(session_id, {}).get("cancelled_order_id")
            if saved_order is not None:
                reply_text = (
                    f"Em đã tạo thành công đơn **{saved_order['order_id']}** "
                    f"(tổng thanh toán: **{saved_order['total_amount']:,}đ**)."
                )
            elif cancelled_id is not None:
                reply_text = (
                    f"Em đã thu hồi đơn **{cancelled_id}** và hủy mã VietQR cũ. "
                    "Anh/chị muốn đổi sang sản phẩm nào để em tư vấn lại ạ?"
                )
            else:
                raise

        if not reply_text:
            reply_text = "Xin lỗi anh/chị, hệ thống đang bận một chút. Anh/chị nhắn lại giúp em nhé!"

        artifacts = SESSION_ARTIFACTS.get(session_id, {})
        return ChatResponse(
            session_id=session_id,
            reply=reply_text,
            vietqr=artifacts.get("vietqr"),
            order_summary=artifacts.get("order_summary"),
            cancelled_order_id=artifacts.get("cancelled_order_id"),
        )


def reset_session(session_id: str) -> None:
    """Xóa lịch sử chat an toàn theo khóa phiên và tự thu hồi đơn MoMo chưa thanh toán (nếu có)."""
    lock = _get_session_lock(session_id)
    with lock:
        pending_oid: str | None = None
        with _STATE_LOCK:
            SESSIONS.pop(session_id, None)
            SESSION_ARTIFACTS.pop(session_id, None)
            SESSION_PHONES.pop(session_id, None)
            pending_oid = ACTIVE_MOMO_ORDERS.pop(session_id, None)
        if pending_oid:
            try:
                cancel_pending_momo_order(pending_oid)
            except Exception:
                pass
    with _STATE_LOCK:
        if not lock.locked() and session_id not in SESSIONS:
            SESSION_LOCKS.pop(session_id, None)