USE inventory_agent;

INSERT INTO products (product_id, product_name, category, description, is_active)
VALUES
    ('PHY-LAB-01', 'Tài liệu thí nghiệm Vật lý đại cương 1', 'textbook', 'Giáo trình thực hành Vật lý 1', TRUE),
    ('PHY-LAB-02', 'Tài liệu thí nghiệm Vật lý đại cương 2', 'textbook', 'Giáo trình thực hành Vật lý 2', TRUE),
    ('PHY-LAB-03', 'Tài liệu thí nghiệm Vật lý đại cương 3', 'textbook', 'Giáo trình thực hành Vật lý 3', TRUE),
    ('CALC-FX580', 'Máy tính khoa học Casio fx-580VN X', 'calculator', 'Máy tính cầm tay cho sinh viên kỹ thuật', TRUE),
    ('NOTE-A4-200', 'Vở ghi chép A4 200 trang', 'stationery', 'Giấy định lượng 70gsm', TRUE)
ON DUPLICATE KEY UPDATE
    product_name = VALUES(product_name),
    category = VALUES(category),
    description = VALUES(description);

INSERT INTO inventory (product_id, on_hand, reserved)
VALUES
    ('PHY-LAB-01', 50, 32),
    ('PHY-LAB-02', 40, 0),
    ('PHY-LAB-03', 10, 10),
    ('CALC-FX580', 25, 5),
    ('NOTE-A4-200', 100, 0)
ON DUPLICATE KEY UPDATE
    on_hand = VALUES(on_hand),
    reserved = VALUES(reserved);