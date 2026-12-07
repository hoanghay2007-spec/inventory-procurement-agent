USE inventory_agent;

-- TV4 seed data must use the canonical Product IDs from data/products/products.json.
-- Quantities here are deterministic demo fixtures; TV4 owns DB loading and runtime stock.
-- Reset reserved to zero on reseed; never seed active reservations without reservation rows.
INSERT INTO products (product_id, product_name, category, description, is_active)
VALUES
    ('PHY-LAB-01', 'Tài liệu thí nghiệm Vật lý đại cương 1', 'lab_manual', 'Product Dataset SKU PHY-LAB-01', TRUE),
    ('PHY-LAB-02', 'Tài liệu thí nghiệm Vật lý đại cương 2', 'lab_manual', 'Product Dataset SKU PHY-LAB-02', TRUE),
    ('PHY-LAB-03', 'Tài liệu thí nghiệm Vật lý đại cương 3', 'lab_manual', 'Product Dataset SKU PHY-LAB-03', TRUE),
    ('TXT-MATH-01', 'Giáo trình Giải tích 1 (tái bản 2024)', 'textbook', 'Product Dataset SKU TXT-MATH-01', TRUE),
    ('TXT-MATH-01B', 'Giáo trình Giải tích 1 (tái bản 2021)', 'textbook', 'Product Dataset SKU TXT-MATH-01B', TRUE),
    ('TXT-MATH-02', 'Giáo trình Giải tích 2', 'textbook', 'Product Dataset SKU TXT-MATH-02', TRUE),
    ('TXT-LA-01', 'Giáo trình Đại số tuyến tính', 'textbook', 'Product Dataset SKU TXT-LA-01', TRUE),
    ('TXT-PHY-01', 'Giáo trình Vật lý đại cương 1', 'textbook', 'Product Dataset SKU TXT-PHY-01', TRUE),
    ('TXT-PHY-02', 'Giáo trình Vật lý đại cương 2', 'textbook', 'Product Dataset SKU TXT-PHY-02', TRUE),
    ('TXT-CS-01', 'Giáo trình Nhập môn lập trình', 'textbook', 'Product Dataset SKU TXT-CS-01', TRUE),
    ('REF-MATH-01', 'Bài tập Giải tích 1', 'reference_book', 'Product Dataset SKU REF-MATH-01', TRUE),
    ('REF-PHY-01', 'Bài tập Vật lý đại cương 1', 'reference_book', 'Product Dataset SKU REF-PHY-01', TRUE),
    ('REF-DS-01', 'Cấu trúc dữ liệu và giải thuật', 'reference_book', 'Product Dataset SKU REF-DS-01', TRUE),
    ('REF-ENG-01', 'Luyện thi TOEIC 600+', 'reference_book', 'Product Dataset SKU REF-ENG-01', TRUE),
    ('CALC-570VN', 'Máy tính Casio fx-570VN Plus', 'calculator', 'Product Dataset SKU CALC-570VN', TRUE),
    ('CALC-580VNX', 'Máy tính Casio fx-580VN X', 'calculator', 'Product Dataset SKU CALC-580VNX', TRUE),
    ('CALC-VN570', 'Máy tính Vinacal 570ES Plus II', 'calculator', 'Product Dataset SKU CALC-VN570', TRUE),
    ('CALC-BASIC', 'Máy tính cầm tay cơ bản 12 số', 'calculator', 'Product Dataset SKU CALC-BASIC', TRUE),
    ('PEN-BLUE-TL', 'Bút bi xanh Thiên Long TL-027', 'stationery', 'Product Dataset SKU PEN-BLUE-TL', TRUE),
    ('PEN-BLUE-BN', 'Bút bi xanh Bến Nghé B-01', 'stationery', 'Product Dataset SKU PEN-BLUE-BN', TRUE),
    ('PEN-BLACK-TL', 'Bút bi đen Thiên Long TL-027', 'stationery', 'Product Dataset SKU PEN-BLACK-TL', TRUE),
    ('NB-200-A4', 'Vở kẻ ngang A4 200 trang', 'stationery', 'Product Dataset SKU NB-200-A4', TRUE),
    ('NB-120-B5', 'Vở kẻ ngang B5 120 trang', 'stationery', 'Product Dataset SKU NB-120-B5', TRUE),
    ('PAPER-A4-70', 'Giấy in A4 70gsm (ram 500 tờ)', 'stationery', 'Product Dataset SKU PAPER-A4-70', TRUE),
    ('PAPER-A4-80', 'Giấy in A4 80gsm (ram 500 tờ)', 'stationery', 'Product Dataset SKU PAPER-A4-80', TRUE),
    ('GRAPH-PAPER', 'Giấy kẻ ô ly vẽ đồ thị thí nghiệm', 'stationery', 'Product Dataset SKU GRAPH-PAPER', TRUE),
    ('USB-32-A', 'USB Kingston 32GB', 'accessory', 'Product Dataset SKU USB-32-A', TRUE),
    ('USB-32-B', 'USB SanDisk 32GB', 'accessory', 'Product Dataset SKU USB-32-B', TRUE),
    ('USB-64-A', 'USB Kingston 64GB', 'accessory', 'Product Dataset SKU USB-64-A', TRUE),
    ('LABCOAT-M', 'Áo blouse thí nghiệm size M', 'accessory', 'Product Dataset SKU LABCOAT-M', TRUE),
    ('LABCOAT-L', 'Áo blouse thí nghiệm size L', 'accessory', 'Product Dataset SKU LABCOAT-L', TRUE)
ON DUPLICATE KEY UPDATE
    product_name = VALUES(product_name),
    category = VALUES(category),
    description = VALUES(description),
    is_active = VALUES(is_active);

-- Synthetic baseline stock from TV2 dataset. Existing test reservations are not represented here.
INSERT INTO inventory (product_id, on_hand, reserved)
VALUES
    ('PHY-LAB-01', 18, 0),
    ('PHY-LAB-02', 40, 0),
    ('PHY-LAB-03', 0, 0),
    ('TXT-MATH-01', 3, 0),
    ('TXT-MATH-01B', 15, 0),
    ('TXT-MATH-02', 25, 0),
    ('TXT-LA-01', 30, 0),
    ('TXT-PHY-01', 12, 0),
    ('TXT-PHY-02', 8, 0),
    ('TXT-CS-01', 20, 0),
    ('REF-MATH-01', 10, 0),
    ('REF-PHY-01', 6, 0),
    ('REF-DS-01', 5, 0),
    ('REF-ENG-01', 4, 0),
    ('CALC-570VN', 5, 0),
    ('CALC-580VNX', 20, 0),
    ('CALC-VN570', 15, 0),
    ('CALC-BASIC', 30, 0),
    ('PEN-BLUE-TL', 200, 0),
    ('PEN-BLUE-BN', 150, 0),
    ('PEN-BLACK-TL', 120, 0),
    ('NB-200-A4', 60, 0),
    ('NB-120-B5', 80, 0),
    ('PAPER-A4-70', 25, 0),
    ('PAPER-A4-80', 10, 0),
    ('GRAPH-PAPER', 40, 0),
    ('USB-32-A', 0, 0),
    ('USB-32-B', 12, 0),
    ('USB-64-A', 7, 0),
    ('LABCOAT-M', 10, 0),
    ('LABCOAT-L', 6, 0)
ON DUPLICATE KEY UPDATE
    on_hand = VALUES(on_hand),
    reserved = 0;
