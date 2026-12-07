-- =====================================================================
-- Inventory & Procurement Planning Agent - MySQL Schema (TV4)
-- Engine: InnoDB | Charset: utf8mb4 | Timezone: UTC
-- =====================================================================

CREATE DATABASE IF NOT EXISTS inventory_agent
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE inventory_agent;

-- 1. Bảng Product: Danh mục sản phẩm (SKU chuẩn, deterministic lookup)
CREATE TABLE IF NOT EXISTS products (
    product_id   VARCHAR(64)  NOT NULL,
    product_name VARCHAR(255) NOT NULL,
    category     VARCHAR(100) NULL,
    description  TEXT         NULL,
    is_active    BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at   DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at   DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (product_id),
    INDEX idx_products_name (product_name),
    INDEX idx_products_category (category)
) ENGINE=InnoDB;

-- 2. Bảng Inventory: Trạng thái tồn kho & bảo vệ bất biến (0 <= reserved <= on_hand)
CREATE TABLE IF NOT EXISTS inventory (
    product_id VARCHAR(64) NOT NULL,
    on_hand    INT         NOT NULL DEFAULT 0,
    reserved   INT         NOT NULL DEFAULT 0,
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (product_id),
    CONSTRAINT fk_inventory_product
        FOREIGN KEY (product_id) REFERENCES products(product_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_inventory_non_negative
        CHECK (on_hand >= 0 AND reserved >= 0),
    CONSTRAINT chk_inventory_invariant
        CHECK (reserved <= on_hand)
) ENGINE=InnoDB;

-- 3. Bảng Reservation: State Machine (HELD -> FULFILLED | CANCELLED | EXPIRED)
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id    VARCHAR(64) NOT NULL,
    product_id        VARCHAR(64) NOT NULL,
    quantity          INT         NOT NULL,
    status            ENUM('HELD', 'FULFILLED', 'CANCELLED', 'EXPIRED') NOT NULL DEFAULT 'HELD',
    created_at        DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    expires_at        DATETIME(6) NOT NULL,
    updated_at        DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    status_changed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (reservation_id),
    CONSTRAINT fk_reservations_product
        FOREIGN KEY (product_id) REFERENCES products(product_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_reservations_quantity
        CHECK (quantity > 0),
    INDEX idx_reservations_status_expires (status, expires_at),
    INDEX idx_reservations_product_status (product_id, status)
) ENGINE=InnoDB;

-- 4. Bảng ProcessedRequest: Idempotency Persistence cho thao tác ghi
CREATE TABLE IF NOT EXISTS processed_requests (
    idempotency_key VARCHAR(128) NOT NULL,
    operation       VARCHAR(64)  NOT NULL,
    request_hash    CHAR(64)     NOT NULL,
    http_status     INT          NOT NULL DEFAULT 200,
    stored_response JSON         NOT NULL,
    created_at      DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (idempotency_key),
    INDEX idx_processed_operation_created (operation, created_at)
) ENGINE=InnoDB;

-- 5. Bảng KnowledgeItem (BẢN ĐỀ XUẤT - Chờ TV2 xác nhận schema cuối cùng)
CREATE TABLE IF NOT EXISTS knowledge_items (
    knowledge_id VARCHAR(64)  NOT NULL,
    content      JSON         NOT NULL,
    source_agent VARCHAR(128) NOT NULL,
    provenance   VARCHAR(255) NULL,
    version      VARCHAR(64)  NOT NULL,
    timestamp    DATETIME(6)  NOT NULL,
    ttl_seconds  INT          NOT NULL,
    confidence   DECIMAL(5,4) NULL,
    status       VARCHAR(32)  NOT NULL DEFAULT 'ACTIVE',
    created_at   DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at   DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (knowledge_id),
    CONSTRAINT chk_knowledge_ttl
        CHECK (ttl_seconds >= 0),
    INDEX idx_knowledge_source_status (source_agent, status)
) ENGINE=InnoDB;