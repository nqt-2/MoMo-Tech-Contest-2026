# Báo cáo Kiểm thử, Sửa lỗi & Các bước Hoàn thiện Dự án MoMo Demo Shop

> **Trạng thái kiểm thử:** Toàn bộ vòng kiểm thử cuối cùng đã đạt **100%** (`test_orders.py` đạt `ALL CHECKS PASSED`, `test_stress.py` đạt `8/8`, kiểm tra cú pháp JS/Python đạt, và bài test kết nối trực tiếp 4 tài khoản song song tới Google Sheets + Gemini API đạt `4/4` — bộ nhớ đệm giúp giảm thời gian đọc từ `2618ms` xuống `0.10ms`).

Mình đã hoàn tất vòng lặp **Stress Test → Sửa lỗi → Stress Test lại** trên bản project mới nhất (`262ee78`) cho đến khi **toàn bộ kiểm thử đạt 100%, không còn lỗi**. Dưới đây là tổng kết chi tiết mọi thay đổi, kết quả đo thực tế và các bước cuối cùng để chốt dự án.

---

## 1. Những gì đã thay đổi & Mục đích (Giải thích dễ hiểu)

### A. Tầng Dữ liệu & Backend (Chống sập tải & bảo toàn tồn kho)

1. **Thêm Bộ nhớ đệm TTL Cache 5 giây + Single-Flight Lock trong `src/db/sheets.py`:**
   - **Vấn đề cũ:** Trước đây mỗi lần Dashboard B2B tự tải lại (5 giây/lần) hay khách hỏi kho đều gọi thẳng lên Google Sheets, khiến 4 khách + 1 Dashboard ngốn **59/60 lượt đọc/phút** — mở thêm 1 tab là sập lỗi `429 Quota Exceeded` (`HTTP 503`).
   - **Đã sửa:** Lưu tạm kết quả đọc từng bảng (`Products`, `Orders`, `Customers`) trong **5 giây**, có khóa riêng từng bảng để nếu 4 khách cùng hỏi 1 lúc thì chỉ gửi đúng **1 lệnh** lên Google (Single-Flight). Ngay khi có lệnh ghi/cập nhật đơn hoặc tồn kho, hệ thống lập tức xóa đệm đúng bảng vừa đổi nên dữ liệu vẫn **real-time 100%**.
   - **Hiệu quả đo thực tế:** Lượt đọc khi stress test tụt từ **59 reads → 14 reads** (dù chạy gấp đôi tải 24 lượt Dashboard + 4 khách), thời gian đọc kho thực tế giảm từ **`2618.1ms` xuống `0.10ms`** khi trúng đệm.

2. **Hoàn kho dự phòng (Compensating Rollback) & Khóa mã giảm giá trong `src/routers/orders.py`:**
   - **Vấn đề cũ:** Trước đây hệ thống ghi đơn vào `Orders` trước rồi mới trừ tồn kho ở `Products`; nếu Google Sheets nghẽn ngay giữa 2 bước sẽ sinh ra **"đơn hàng ma"** (API báo lỗi `503` cho khách đặt lại, nhưng đơn vẫn lọt vào Sheets mà kho không trừ).
   - **Đã sửa:** Đảo sang **trừ kho trước → ghi đơn sau**. Nếu bước trừ kho lỗi thì chưa có đơn nào được tạo; nếu bước ghi đơn lỗi thì hệ thống tự động **cộng trả lại tồn kho cũ ngay lập tức**. Đồng thời bọc `DISCOUNT_LOCK` chống xung đột đa luồng khi nhiều khách áp mã giảm giá cùng lúc.

3. **Sửa lỗi hết hạn khuyến mãi xóa nhầm mã còn hạn trong `src/routers/chat.py`:**
   - **Vấn đề cũ:** Khi quản lý gửi 1 mã VIP ngắn hạn (VD `VIP25` 1 phút) rồi mã này hết hạn, hệ thống gọi `clear_promo_discounts()` xóa trắng luôn cả các mã còn hạn (như `SALE15` 60 phút) mà khách khác đang cầm để thanh toán.
   - **Đã sửa:** Giữ đúng thiết kế 1 banner hiện hành trên Dashboard B2B (`LATEST_PROMO` có khóa `PROMO_LOCK`), nhưng khi 1 đợt hết hạn tự nhiên thì **chỉ gỡ đúng mã vừa hết hạn** (`remove_promo_discount`), không làm hỏng giỏ hàng của khách khác. Nút *"Tắt khuyến mãi"* (`POST /promotions/clear`) của quản lý vẫn tắt toàn bộ như cũ.

### B. Tầng Trợ lý AI (`src/services/ai_agent.py`)

4. **Khóa phiên hội thoại an toàn khi bấm `Làm mới` & Tự động thu hồi đơn MoMo cũ:**
   - **Vấn đề cũ:**
     1. Nếu khách bấm `Làm mới` (`/chat/reset`) đúng lúc AI vừa tạo đơn xong mà chưa kịp trả lời, thẻ VietQR bị xóa mất giữa chừng và đơn MoMo bị treo giam kho vĩnh viễn.
     2. Nếu khách đặt 2 đơn MoMo liên tiếp chưa trả tiền trong 1 phiên, đơn cũ bị ghi đè mất dấu và kẹt tồn kho.
   - **Đã sửa:**
     - `reset_session()` chờ khóa phiên xử lý xong rồi mới dọn phiên, đồng thời **tự động thu hồi đơn MoMo đang chờ quét QR và hoàn lại tồn kho**.
     - Khi `tao_don_hang()` tạo đơn mới mà phiên đó vẫn còn đơn MoMo cũ chưa thanh toán, hệ thống **tự động hủy đơn cũ, hoàn kho** và gửi `cancelled_order_id` về để Frontend tự khóa thẻ QR cũ ngay trên khung chat.
     - Bảo vệ khởi tạo `_get_client()` bằng `_CLIENT_LOCK` và tránh xóa nhầm phiên đang bận khi đạt ngưỡng `MAX_SESSIONS`.

### C. Giao diện Khách hàng B2C (`frontend/customer/index.html`, `style.css`, `app.js`)

*(Tuân thủ trọn vẹn `GEMINI.md`: giữ đúng 3 file, giữ `const API_BASE_URL = "http://127.0.0.1:8000";` dòng 1, giữ nguyên 3 luồng API và không chạm vào `src/schemas.py`).*

5. **Tự động cách ly phiên khi chuyển `Khách demo`:** Khi đổi hồ sơ khách trên dropdown, giao diện tự gọi `resetChat()` (thu hồi luôn QR cũ nếu có) và hiện nhãn phân cách `.system-divider` (*"Đang đóng vai: ..."*) — không bao giờ bị lẫn trí nhớ AI giữa khách VIP và khách rủi ro cao lúc demo.
6. **Đèn trạng thái kết nối thực tế trên Header:** Cập nhật `#status-dot` (xanh khi trực tuyến, đỏ `.is-offline` khi tắt nhầm Backend) dựa ngay trên vòng lặp polling 4s có sẵn.
7. **Đồng bộ mượt trạng thái VietQR với Dashboard B2B:** Nếu chủ shop bên B2B đã bấm *Từ chối* hoặc *Khớp đủ tiền* trước đó, khi khách bấm nút mô phỏng thanh toán trên thẻ VietQR cũ, giao diện sẽ tự khóa thẻ (`Đã hủy`) hoặc đổi sang xanh lá (`Đã thanh toán`) thay vì báo lỗi đỏ khó hiểu. Khóa tạm nút `Làm mới` và dropdown `Khách demo` trong lúc AI đang trả lời để chống bấm nhầm.

### D. Tài liệu, Đóng gói & Kiểm thử

8. Viết hoàn chỉnh `README.md` (trước đó 0 byte), bổ sung `joblib` & `httpx` vào `requirements.txt`, thêm `.vscode/` vào `.gitignore`, và hoàn thiện bộ 8 kịch bản chịu tải tại `tests/test_stress.py`.

---

## 2. Kết quả kiểm chứng sau sửa lỗi

- **`node --check` & `py_compile`:** Đạt 100%, không lỗi cú pháp.
- **`python -m tests.test_orders` (Kiểm thử nghiệp vụ & hồi quy):** **`ALL CHECKS PASSED`** (100%).
- **`python -m tests.test_stress` (8 kịch bản Stress Test đa luồng):** **Đạt 8/8 (100%)**, bao gồm kiểm chứng định luật bảo toàn tồn kho sau 8 luồng đặt/duyệt/hủy đồng thời (`{'P001': 22, 'P004': 0, 'P006': 17}` khớp tuyệt đối).
- **Live Probe 4 tài khoản thật song song tới Google Sheets + Gemini (`gemini-3.5-flash-lite`):** **Đạt 4/4 (100%)**, Google Sheets warm cache chỉ mất **`0.10ms`**.

---

## 3. Các bước cuối cùng để hoàn thiện dự án

### Bước 1: Commit & Đồng bộ Git với Dev B (Thái)

1. Kiểm tra lại `git status` và đẩy toàn bộ bản sửa ổn định này lên nhánh `frontend` rồi mở Pull Request vào `master`:
   ```powershell
   git add .gitignore README.md requirements.txt frontend/customer/ src/ tests/test_stress.py
   git commit -m "fix(stability): add Sheets TTL cache, atomic stock rollback, session lock & B2C UX sync"
   git push origin frontend
   ```
2. **Lưu ý về nhánh `origin/login(test)` của Thái (commit `f771cbd` lúc 16:04):** Thái đang thử nghiệm tính năng Đăng nhập/Đăng ký trên nhánh riêng `login(test)` (bỏ Persona Switcher). Hai bạn nên họp nhanh 5 phút để quyết định **1 trong 2 hướng**:
   - *Phương án an toàn (khuyên dùng nếu sát deadline):* Giữ nhánh `master` ổn định hiện tại (có Persona Switcher 1-click cực nhanh khi demo) và chỉ gộp thêm `login(test)` nếu đã test kỹ hết không vỡ các luồng trên.
   - *Phương án gộp Login:* Merge PR này của bạn vào `master` trước, sau đó Thái rebase `login(test)` lên `master` (để hưởng luôn TTL Cache 5s & các bản vá vừa làm).

### Bước 2: Có cần Deploy lên AWS không?

- **CÓ — RẤT NÊN DEPLOY (nhưng có thứ tự ưu tiên rõ ràng):**
  - Trong `ideas.txt` & `TODO.md`, nhóm bạn đã cam kết kiến trúc triển khai **AWS EC2 (Backend) + AWS S3 (Frontend)** (tận dụng credit giveaway của MoMo Tech Contest). Có link live để BGK tự mở bằng điện thoại/laptop quét thử VietQR sẽ **ăn điểm triển khai thực tế rất cao**.
  - **Cách làm gọn nhẹ nhất (~30–45 phút do Dev B làm chính, Dev A đổi 1 dòng):**
    1. **EC2 (Ubuntu):** Clone nhánh `master`, cài `pip install -r requirements.txt`, copy `.env` và `credentials.json` qua `scp`, mở port `8000` (Security Group) và chạy `uvicorn src.main:app --host 0.0.0.0 --port 8000` qua `systemd` (hoặc `tmux`).
    2. **S3 Static Website Hosting (HTTP):** Đổi đúng **dòng 1** `API_BASE_URL` ở `frontend/customer/app.js` và `frontend/dashboard/dashboard.js` sang `http://<EC2_PUBLIC_IP>:8000`, sau đó upload 2 thư mục `customer/` và `dashboard/` lên S3. *(Dùng cùng giao thức `http://` ở cả S3 Website và EC2 để không bị lỗi Mixed Content; nếu muốn dùng `https://` thì gắn thêm Nginx + Let's Encrypt trên EC2).*
  - **Mẹo chống rủi ro:** Luôn chạy thử **song song local** trên laptop trước giờ thi; nếu mạng hội trường chặn port `8000` của AWS thì chuyển ngay sang bản local đã sẵn sàng.

### Bước 3: Chuẩn bị trước giờ Pitching (30 phút cuối)

1. Chạy `python scripts/seed_data.py` để làm mới dữ liệu kho và đơn mẫu đẹp trên Google Sheets.
2. Kiểm tra `.env` đã điền số tài khoản ngân hàng thật ở `VIETQR_BANK_ID` / `VIETQR_ACCOUNT_NO` để BGK có thể giơ điện thoại mở app MoMo quét thử thấy tự điền đúng số tiền & mã đơn.
3. Diễn tập kịch bản 4 phút chia đôi màn hình (**Trái: B2C của Sơn | Phải: B2B của Thái**) và **quay sẵn 1 video màn hình dự phòng** cho cả 4 luồng (PR từ B2B → Tư vấn kho hết hàng → Chốt VietQR + lệch tiền/khớp đủ → Khách bom hàng COD bị ML gắn Đỏ & chủ shop hủy hoàn kho).
