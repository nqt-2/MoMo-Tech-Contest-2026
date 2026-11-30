import gspread

PRODUCTS = [
    {"product_id": "P001", "product_name": "Áo Thun Basic Cotton Trắng", "category": "Áo", "price": 220000, "stock_quantity": 25, "description": "Cotton 2 chiều 250gsm, form rộng unisex, màu trắng, size M (50-62kg) L (63-75kg) XL (76-88kg)."},
    {"product_id": "P002", "product_name": "Áo Thun Graphic Street Đen", "category": "Áo", "price": 280000, "stock_quantity": 0, "description": "Cotton 100% in lụa nổi mặt lưng, form boxy, màu đen, size M/L/XL."},
    {"product_id": "P003", "product_name": "Áo Polo Pique Xanh Navy", "category": "Áo", "price": 340000, "stock_quantity": 18, "description": "Vải cá sấu thoáng mát ít nhăn, cổ dệt bo đứng form, size M/L/XL."},
    {"product_id": "P004", "product_name": "Áo Hoodie Nỉ Bông Xám Tiêu", "category": "Áo", "price": 490000, "stock_quantity": 2, "description": "Nỉ bông dày 380gsm giữ ấm tốt, mũ 2 lớp, form oversize, size M/L/XL."},
    {"product_id": "P005", "product_name": "Áo Sơ Mi Oxford Kem", "category": "Áo", "price": 360000, "stock_quantity": 14, "description": "Vải Oxford mềm đứng form, phù hợp đi học và công sở, màu kem, size M/L/XL."},
    {"product_id": "P006", "product_name": "Quần Jeans Ống Suông Xanh Nhạt", "category": "Quần", "price": 480000, "stock_quantity": 16, "description": "Denim 13oz không co giãn, cạp cao tôn dáng, wash xanh nhạt, size 28-32."},
    {"product_id": "P007", "product_name": "Quần Cargo Túi Hộp Rêu", "category": "Quần", "price": 450000, "stock_quantity": 0, "description": "Kaki dày dặn, 6 túi hộp, dây rút ống tiện lợi, màu xanh rêu, size M/L/XL."},
    {"product_id": "P008", "product_name": "Quần Tây Ống Rộng Đen", "category": "Quần", "price": 420000, "stock_quantity": 20, "description": "Vải tuyết mưa rủ nhẹ không nhăn, xếp ly trước, màu đen, size S/M/L/XL."},
    {"product_id": "P009", "product_name": "Quần Short Kaki Be", "category": "Quần", "price": 260000, "stock_quantity": 22, "description": "Kaki cotton co giãn nhẹ, dài trên gối, lưng thun dây rút, màu be, size M/L/XL."},
    {"product_id": "P010", "product_name": "Chân Váy Xếp Ly Ngắn Đen", "category": "Váy", "price": 310000, "stock_quantity": 2, "description": "Vải kaki mềm có quần bảo hộ bên trong, cạp cao, màu đen, size S/M/L."},
    {"product_id": "P011", "product_name": "Nón Lưỡi Trai Logo Thêu Đen", "category": "Phụ kiện", "price": 180000, "stock_quantity": 30, "description": "Kaki cotton form mềm, thêu logo nổi mặt trước, khóa kim loại chỉnh size."},
    {"product_id": "P012", "product_name": "Túi Tote Canvas Đựng Laptop", "category": "Phụ kiện", "price": 195000, "stock_quantity": 24, "description": "Canvas dày 14oz có khóa kéo và ngăn phụ, đựng vừa laptop 15.6 inch, màu kem."},
]