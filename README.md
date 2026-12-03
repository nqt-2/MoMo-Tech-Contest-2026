# MoMo Demo Shop — Trợ lý Vận hành & Bán hàng Agentic AI

Sản phẩm tham dự **MoMo Tech Contest 2026**: Hệ thống bán hàng và vận hành thương mại điện tử thông minh, kết hợp **Chatbot Bán hàng Agentic AI (B2C)** tích hợp **VietQR MoMo động** với **Mô hình Machine Learning chống bom hàng** và **Dashboard Vận hành thời gian thực (B2B)**.

## Truy cập nhanh — Demo trực tuyến (AWS)

Ban giám khảo có thể trải nghiệm trực tiếp hệ thống đã triển khai trên AWS mà không cần cài đặt:

| Thành phần | Đường dẫn truy cập | Mô tả |
| :--- | :--- | :--- |
| **Chatbot Khách hàng (B2C)** | [http://175.41.183.149/customer/](http://175.41.183.149/customer/) | Giao diện trò chuyện đặt hàng, nhận mã PR & thanh toán VietQR động |
| **Dashboard Chủ shop (B2B)** | [http://175.41.183.149/admin/](http://175.41.183.149/admin/) | Theo dõi KPI, cảnh báo bom hàng (`Red`), đối soát & phát chiến dịch PR |
| **Swagger API Docs** | [http://175.41.183.149/docs](http://175.41.183.149/docs) | Tài liệu & kiểm thử trực tiếp các endpoint FastAPI |
| **Health Check** | [http://175.41.183.149/health](http://175.41.183.149/health) | Kiểm tra trạng thái hoạt động của Backend |

## 1. Kiến trúc hệ thống & Công nghệ

- **Giao diện Khách hàng — B2C (`frontend/customer/`):** HTML, CSS, JavaScript thuần (chạy trực tiếp không cần bước build). Hỗ trợ trò chuyện tư vấn, nhận diện khách quen & người nhận hộ (`recipient_name`), nhận popup khuyến mãi PR real-time (polling 4s), biên lai VietQR động (đếm ngược 5 phút, tự thu hồi khi hết hạn/đổi ý), phiếu xác nhận đơn COD và mô phỏng đối soát thanh toán.
- **Dashboard Vận hành — B2B (`frontend/dashboard/`):** HTML, CSS, JavaScript + Chart.js. Theo dõi KPI & biểu đồ doanh thu/rủi ro real-time (polling 5s), cảnh báo đơn Đỏ (`Red`), bảng đối soát lệch tiền (`Mismatch`), quản lý tồn kho và trạm phát chiến dịch PR/Re-marketing có thời hạn.
- **Backend (`src/`):** Python FastAPI
  - `src/services/ai_agent.py`: Gemini API + 4 hàm Function Calling (`kiem_tra_ton_kho`, `kiem_tra_ma_giam_gia`, `tao_don_hang`, `huy_don_hang_cho_thanh_toan`), khóa phiên hội thoại an toàn và chống ảo giác.
  - `src/services/vietqr.py`: Sinh mã VietQR động qua `img.vietqr.io` tự điền số tiền sau giảm giá và mã đơn hàng.
  - `src/services/risk_model.py`: Mô hình phân loại Scikit-learn (`models/fraud_model.pkl`) dự đoán xác suất bom hàng từ 9 đặc trưng và gắn nhãn `Green` / `Yellow` / `Red`.
  - `src/db/sheets.py`: Kết nối Google Sheets (`Products`, `Orders`, `Customers`) qua `gspread`, tích hợp **In-Memory TTL Cache (5s) + Single-Flight Lock** chống nghẽn Quota 60 reads/phút khi nhiều khách truy cập đồng thời.
- **Triển khai (Deployment):** AWS EC2 (Ubuntu + FastAPI chạy qua `systemd` + Nginx Reverse Proxy phục vụ chung Backend & Frontend B2C/B2B).

## 2. Tính năng nổi bật

1. **Tra cứu tồn kho thực tế & Gợi ý thay thế:** AI luôn kiểm tra kho trước khi tư vấn, tự động xin lỗi và đề xuất sản phẩm cùng phân loại còn hàng khi mã khách hỏi đã hết (`stock_quantity = 0`).
2. **PR / Re-marketing 2 tầng (Toàn shop & Cá nhân hóa VIP):** Quản lý phát mã giảm giá có thời hạn cho toàn shop hoặc riêng từng SĐT mà không ghi đè chiến dịch chung; AI kiểm tra hiệu lực mã qua tool trước khi chốt đơn.
3. **Thanh toán VietQR động & Tự thu hồi thông minh:** Tự khóa thẻ QR cũ và hoàn lại tồn kho nếu hết hạn 5 phút, khách đổi ý sang món khác hoặc chuyển đổi phiên trò chuyện.
4. **Đối soát tài chính & Chống bán âm kho đa luồng:** Khóa đồng bộ `ORDER_LOCK` kết hợp cơ chế hoàn kho dự phòng (compensating rollback) đảm bảo bảo toàn tồn kho tuyệt đối khi nhiều tài khoản cùng đặt mua sản phẩm cuối cùng.
5. **Chấm điểm rủi ro bom hàng bằng ML:** Tự động nhận diện đơn COD bất thường (lịch sử hủy cao, giao khác tỉnh, giá trị đột biến...) để cảnh báo Đỏ trên B2B mà không tiết lộ ra giao diện B2C.

## 3. Hướng dẫn cài đặt & chạy Local

### Yêu cầu
- Python 3.11+
- File `.env` (tạo từ `.env.example`, điền `GEMINI_API_KEY`, thông tin VietQR và `GOOGLE_SHEET_ID`)
- File `credentials.json` (Google Service Account Key có quyền Editor trên Google Sheet — không commit lên Git)

### Cài đặt
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Khởi tạo dữ liệu & chạy 3 thành phần
```powershell
# (Tùy chọn) Reset dữ liệu mẫu Google Sheets & sinh tập train ML
python scripts/seed_data.py (hoặc python -m scripts.seed_data)

# (Tùy chọn) Huấn luyện lại model ML chống bom hàng
python scripts/train_model.py (hoặc python -m scripts.train_model)

# Terminal 1 — Backend FastAPI (Port 8000)
uvicorn src.main:app --reload --port 8000

# Terminal 2 — Giao diện Khách hàng B2C (Port 5500)
python -m http.server 5500 --directory frontend/customer

# Terminal 3 — Giao diện Quản lý B2B (Port 5501)
python -m http.server 5501 --directory frontend/dashboard
```

Sau khi chạy 3 terminal trên, truy cập tại máy local:

| Thành phần | Đường dẫn Local |
| :--- | :--- |
| **Chatbot Khách hàng (B2C)** | [http://127.0.0.1:5500](http://127.0.0.1:5500) |
| **Dashboard Chủ shop (B2B)** | [http://127.0.0.1:5501](http://127.0.0.1:5501) |
| **Swagger API Docs** | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |

### Chạy bộ kiểm thử tự động & Stress Test đa luồng
```powershell
# Kiểm thử nghiệp vụ & hồi quy
python -m tests.test_orders

# Kiểm thử chịu tải đồng thời (4-8 khách hàng + 2 Dashboard B2B + kiểm chứng bảo toàn kho)
python -m tests.test_stress
```

## 4. Đội ngũ phát triển

- **Dev A (Sơn):** Frontend B2C (`frontend/customer/`), UI/UX Chatbot & Biên lai VietQR/COD, System Prompt & kịch bản Gemini AI.
- **Dev B (Thái):** Backend FastAPI, Google Sheets DB, Mô hình ML chống lừa đảo (`scikit-learn`), Dashboard B2B (`frontend/dashboard/`) & Triển khai AWS.
