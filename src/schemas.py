from pydantic import BaseModel, Field
from typing import Literal

class OrderItems(BaseModel):
    product_id: str
    product_name: str
    qty: int = Field(ge = 0)
    price: int = Field(ge = 0)

class OrderCreate(BaseModel):
    customer_phone: str
    customer_name: str
    delivery_city: str
    delivery_address: str
    payment_method: Literal["MoMo", "COD"]
    items: list[OrderItems]

class PaymentUpdate(BaseModel):
    paid_amount: int

class StatusUpdate(BaseModel):
    order_status: Literal["Confirmed", "Completed", "Cancelled"]