from pydantic import BaseModel, Field
from typing import Literal
class OrderItem(BaseModel):
    product_id: str = Field(pattern = r"^P\d{3}$")
    qty: int = Field(gt = 0)

class OrderCreate(BaseModel):
    customer_phone: str = Field(pattern = r"^0\d{9}$")
    customer_name: str = Field(min_length = 1)
    delivery_city: str = Field(min_length = 1)
    delivery_address: str = Field(min_length = 1)
    payment_method: Literal["MoMo", "COD"]
    items: list[OrderItem] = Field(min_length=1)
    discount_code: str | None = None

class PaymentUpdate(BaseModel):
    paid_amount: int = Field(ge = 0)

class StatusUpdate(BaseModel):
    order_status: Literal["Confirmed", "Completed", "Cancelled"]

# --- Schemas cho Chatbot B2C, VietQR & PR

class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, description="Mã phiên hội thoại của khách")
    message: str = Field(..., min_length=1, description="Nội dung tin nhắn của khách")
    customer_phone: str | None = Field(
        default=None, description="SĐT khách (nếu đã chọn/nhập sẵn trên giao diện)"
    )

class VietQRData(BaseModel):
    order_id: str
    amount: int = Field(gt=0)  # Bắt buộc số tiền > 0
    qr_url: str
    bank_id: str
    account_no: str
    account_name: str
    add_info: str

class ChatResponse(BaseModel): 
    session_id: str
    reply: str
    vietqr: VietQRData | None = None #Chỉ có dữ liệu khi vừa chốt đơn MoMo, còn lại sẽ là None
    order_summary: dict | None = None #Tóm tắt đơn hàng vừa tạo (nếu có)
    cancelled_order_id: str | None = None #Mã đơn MoMo vừa được AI thu hồi (nếu có)

class PromoMessage(BaseModel):
    promo_id: str
    title: str
    content: str
    discount_code: str | None = None
    target_phone: str | None = None
    created_at: str
    expires_at: str | None = None


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, description="SĐT khách hàng hoặc tài khoản Admin")
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    customer_phone: str = Field(pattern=r"^0\d{9}$")
    customer_name: str = Field(min_length=1, max_length=100)
    default_city: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=6, max_length=128)


class AuthResponse(BaseModel):
    token: str
    role: Literal["admin", "customer"]
    user: dict
