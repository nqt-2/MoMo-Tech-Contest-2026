from urllib.parse import urlencode, quote

from src.config import (
    VIETQR_ACCOUNT_NAME,
    VIETQR_ACCOUNT_NO,
    VIETQR_BANK_ID,
    VIETQR_TEMPLATE,
)
from src.schemas import VietQRData

def generate_vietqr (
        order_id: str,
        amount: int,
        add_info: str | None = None,
) -> VietQRData:
    """
    Sinh URL ảnh VietQR động qua dịch vụ img.vietqr.io.
    Số tiền (amount) và nội dung chuyển khoản (addInfo = order_id)
    sẽ tự động điền sẵn khi khách quét mã bằng MoMo hoặc app ngân hàng.
    """

    if amount <= 0:
        raise ValueError("Số tiền thanh toán phải lớn hơn 0.")

    transfer_content = (add_info or order_id).strip()
    bank_id = quote(VIETQR_BANK_ID, safe="")
    account_no = quote(VIETQR_ACCOUNT_NO, safe="")
    template = quote(VIETQR_TEMPLATE, safe="")

    query = urlencode (
        {
            "amount": int(amount),
            "addInfo": transfer_content,
            "accountName": VIETQR_ACCOUNT_NAME,
        }
    )
    qr_url = f"https://img.vietqr.io/image/{bank_id}-{account_no}-{template}.png?{query}"

    return VietQRData(
        order_id = order_id,
        amount = int(amount),
        qr_url = qr_url,
        bank_id = VIETQR_BANK_ID,
        account_no = VIETQR_ACCOUNT_NO,
        account_name = VIETQR_ACCOUNT_NAME,
        add_info = transfer_content,
    )