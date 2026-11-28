# 📌 NGỮ CẢNH DỰ ÁN (PROJECT CONTEXT)

*   **Tên dự án:** Trợ lý Vận hành & Bán hàng Agentic AI (Tham gia Hackathon của MoMo).
*   **Mục tiêu:** Xây dựng AI Agent thay con người tư vấn, chốt đơn (B2C) và tự động cập nhật tồn kho, đối soát dòng tiền, chấm điểm rủi ro bom hàng (B2B).
*   **Tech Stack:** 
    *   **Frontend (Giao diện):** HTML, CSS, JavaScript (JS thuần, gọi API).
    *   **Backend (Lớp trung gian):** Python (FastAPI).
    *   **AI & ML:** Gemini API (dùng Function Calling) + Scikit-learn (Mô hình phân loại).
    *   **Database:** Google Sheets API (Mock DB).
*   **Nhân sự:**
    *   **Sơn (Dev A):** Frontend HTML/JS, khung Chatbot B2C, Prompting & Gemini Function Calling, UI sinh mã VietQR MoMo.
    *   **Thái (Dev B):** Backend FastAPI, Google Sheets DB, Train ML Model (Scikit-learn) chấm điểm rủi ro, Dashboard B2B, Deploy AWS.

---

# 📊 CẤU TRÚC DATASET (GOOGLE SHEETS MOCK DB)

Hệ thống sử dụng Google Sheets làm Mock DB, tối ưu cho tốc độ Hackathon (hạn chế số lần gọi API) và phục vụ trực tiếp cho Dashboard B2B + mô hình Machine Learning. Gồm **3 bảng dữ liệu chính** (`Products`, `Orders`, `Customers`) và **1 bảng tài liệu** (`Data_Dictionary`):

### 1. Sheet: `Products` (Dữ liệu Sản phẩm & Tồn kho)
*Mục đích:* Cung cấp context (đặc tính, giá, số lượng) để Gemini đọc và tư vấn cho khách. Gộp chung tồn kho vào đây để giảm số lần gọi API.
*   `product_id`: Mã sản phẩm (Khóa chính, VD: `P001`).
*   `product_name`: Tên sản phẩm.
*   `category`: Phân loại (`Áo`, `Quần`, `Váy`, `Phụ kiện`...).
*   `price`: Giá bán (Số nguyên thô, đơn vị VND, VD: `220000`).
*   `stock_quantity`: Số lượng tồn kho thực tế (tự động trừ lùi khi tạo đơn).
*   `description`: Mô tả chi tiết (Chất liệu, màu, form, size — ngữ cảnh để AI tư vấn).

### 2. Sheet: `Orders` (Dữ liệu Giao dịch / Đơn hàng)
*Mục đích:* Lưu lịch sử mua hàng, đối soát dòng tiền và hiển thị lên Dashboard B2B.
*Chiến thuật:* Giữ quy tắc **1 đơn hàng = 1 dòng** (tránh lặp `total_amount` và `risk_score`). Chi tiết các món trong giỏ được gói gọn trong cột `items_json` (thay cho sheet `Order_Items` để giảm API call và tránh lệch dữ liệu khi không có transaction).
*   `order_id`: Mã đơn hàng (Khóa chính, dạng `ORD_YYYYMMDD_NNN`).
*   `timestamp`: Thời gian chốt đơn (`YYYY-MM-DD HH:MM:SS`).
*   `customer_phone`: Số điện thoại khách hàng (Khóa ngoại → `Customers.customer_phone`, lưu dạng Plain Text giữ số `0` đầu).
*   `items_json`: Chuỗi JSON mảng sản phẩm trong đơn (`[{"id":"P001","name":"...","qty":2,"price":220000}]`).
*   `delivery_city`: Tỉnh/Thành phố giao hàng (dùng thay cho zip code để AI chuẩn hóa chính xác và làm feature ML).
*   `delivery_address`: Địa chỉ giao hàng chi tiết.
*   `total_quantity`: Tổng số lượng sản phẩm trong đơn.
*   `total_amount`: Tổng số tiền đơn hàng cần thanh toán (VND).
*   `paid_amount`: Số tiền thực nhận từ cổng thanh toán MoMo (`0` nếu COD/chưa trả; so sánh với `total_amount` để phát hiện lệch số).
*   `payment_method`: `MoMo` | `COD`.
*   `payment_status`: `Pending` | `Paid` | `Mismatch` | `Failed`.
*   `order_status`: `Pending` | `Confirmed` | `Completed` | `Cancelled` (tách riêng trạng thái vận hành để duyệt/hủy đơn COD & đơn Đỏ).
*   `risk_score`: `Green` | `Yellow` | `Red` (nhãn rủi ro bom hàng từ Scikit-learn).

### 3. Sheet: `Customers` (Hồ sơ Khách hàng & Lịch sử Hành vi)
*Mục đích:* Tra cứu nhanh lịch sử uy tín của khách khi chấm điểm rủi ro ML, gọi xác nhận đơn Đỏ và gửi tin PR/Re-marketing. Dùng luôn `customer_phone` làm khóa chính để không cần hệ thống đăng nhập.
*   `customer_phone`: Số điện thoại khách hàng (Khóa chính, lưu dạng Plain Text).
*   `customer_name`: Tên khách hàng.
*   `default_city`: Tỉnh/Thành phố nhận hàng thường xuyên nhất.
*   `total_successful_orders`: Tổng số đơn có `order_status = Completed`.
*   `total_cancelled_orders`: Tổng số đơn bom/hủy (`order_status = Cancelled`).
*   `average_order_value`: Giá trị đơn hàng trung bình (VND).

### 4. Sheet: `Data_Dictionary` (Từ điển Dữ liệu)
*Mục đích:* Giải thích đầy đủ 25 features của 3 sheet trên (kiểu dữ liệu, khoảng giá trị, ý nghĩa, khóa liên kết).

---

# 🤖 DATASET TRAIN ML & SEED DATA

*   **Script sinh & reset dữ liệu:** `scripts/seed_data.py` — tự động sinh dữ liệu mẫu nhất quán (`Products`, `Orders`, `Customers`) đẩy lên Google Sheets và tạo bộ train ML offline.
*   **Dataset train ML offline:** `data/train_fraud.csv` (1,500 dòng, tách khỏi Google Sheets để không trộn nhãn `is_fraud` vào bảng vận hành).
*   **Features đầu vào model Scikit-learn:** `cancel_rate`, `total_successful_orders`, `total_cancelled_orders`, `is_cod`, `is_different_city`, `amount_ratio`, `total_amount`, `total_quantity`, `order_hour` → dự đoán `is_fraud` (`0`/`1`), ánh xạ xác suất sang `Green` / `Yellow` / `Red`.

---
