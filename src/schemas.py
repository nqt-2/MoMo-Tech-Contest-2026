from pydantic import BaseModel, Field
from typing import Literal

class OrderItem(BaseModel):
    product_id: str = Field(pattern = r"^P\d{3}$")
    #product_name: str = Field(min_length = 1)
    qty: int = Field(gt = 0)
    #price: int = Field(ge = 0)

class OrderCreate(BaseModel):
    customer_phone: str = Field(pattern = r"^0\d{9}$")
    customer_name: str = Field(min_length = 1)
    delivery_city: str = Field(min_leght = 1)
    delivery_address: str = Field(min_length = 1)
    payment_method: Literal["MoMo", "COD"]
    items: list[OrderItem] = Field(min_length=1)

class PaymentUpdate(BaseModel):
    paid_amount: int = Field(ge = 0)

class StatusUpdate(BaseModel):
    order_status: Literal["Confirmed", "Completed", "Cancelled"]