## LỘ TRÌNH VÀ PHÂN CÔNG CÔNG VIỆC (TIMELINE)
* **Đội ngũ**:
- Dev A (Sơn): Chịu trách nhiệm Frontend B2C, UI Chatbot, và kịch bản lõi Gemini AI.
- Dev B (Thái): Chịu trách nhiệm Backend, ML (Scikit-learn), Google Sheets DB, B2B Dashboard và Deploy AWS.

* **Giai đoạn 1**: Khởi tạo & Định hình (20% thời gian)
  - Sơn: Thiết kế giao diện HTML/CSS/JS cho khung chat; Viết System Prompt cho Gemini; Nghiên cứu API tạo mã QR thanh toán động.
  - Thái: Thiết kế các schema trên Google Sheets (Bảng Sản phẩm, Đơn hàng, Lịch sử KH); Setup project FastAPI kết nối đọc/ghi Sheets.

* **Giai đoạn 2**: Xây lõi Tính năng (40% thời gian)
  - Sơn: Viết code JS gọi API nội bộ từ chat; Tích hợp Gemini Function Calling (chuẩn bị các hàm kiem_tra_kho, tao_don_hang); Xử lý hiển thị QR code ra khung chat.
  - Thái: Code giao diện Dashboard B2B (bảng biểu, biểu đồ); Train model Scikit-learn (Risk Scoring) và xuất file .pkl; Viết API chấm điểm rủi ro.

* **Giai đoạn 3**: Tích hợp chéo (30% thời gian)
  - Sơn: Bắn dữ liệu (payload) đơn hàng chuẩn hóa về API của Thái khi khách chốt đơn; Làm popup/thông báo nhận tin nhắn PR khuyến mãi trên giao diện chat.
  - Thái: Hoàn thiện API nhận đơn hàng, ghi xuống Sheets và kích hoạt model ML đánh giá rủi ro; Code logic tính toán đối soát tài chính trên Dashboard; Cập nhật Dashboard real-time.

* **Giai đoạn 4**: Đóng gói & Pitching (10% thời gian)
  - Sơn: Test các case rủi ro trong hội thoại để tinh chỉnh AI (tránh AI bị ảo giác); Chuẩn bị kịch bản demo vai người mua hàng.
  - Thái: Triển khai toàn bộ Backend và Frontend lên AWS; Chuẩn bị sẵn dữ liệu mẫu đẹp mắt (kho hàng đa dạng, doanh thu biểu đồ) để BGK chấm điểm trải nghiệm.