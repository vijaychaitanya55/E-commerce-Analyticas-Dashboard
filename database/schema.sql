-- ============================================================
-- E-commerce Analytics Dashboard — MySQL schema
-- ============================================================
-- Normalized 4-table design (customers, products, orders, order_items).
-- order_items is the fact table: each row is one product line within
-- one order, so revenue can be computed at the (order, product) grain
-- and rolled up in different directions (by customer, by product, by
-- category, by month) without duplicating rows.
--
-- Run with:  mysql -u root -p < schema.sql
-- ============================================================

CREATE DATABASE IF NOT EXISTS ecommerce_analytics
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE ecommerce_analytics;

DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    customer_id         INT PRIMARY KEY,
    country              VARCHAR(80)  NOT NULL,
    first_purchase_date  DATE NOT NULL
);

CREATE TABLE products (
    product_id     INT AUTO_INCREMENT PRIMARY KEY,
    stock_code     VARCHAR(20)  NOT NULL UNIQUE,
    product_name   VARCHAR(255) NOT NULL,
    category       VARCHAR(80)  NOT NULL,
    avg_unit_price DECIMAL(10, 2) NOT NULL
);

CREATE TABLE orders (
    order_id      INT PRIMARY KEY,
    customer_id   INT NOT NULL,
    order_date    DATE NOT NULL,
    status        ENUM('completed', 'cancelled') NOT NULL DEFAULT 'completed',
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    order_item_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id      INT NOT NULL,
    product_id    INT NOT NULL,
    quantity      INT NOT NULL CHECK (quantity > 0),
    unit_price    DECIMAL(10, 2) NOT NULL,
    FOREIGN KEY (order_id)   REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

-- Indexes that matter for the analytical queries in queries.sql —
-- every one of these supports a JOIN or WHERE/GROUP BY this project
-- actually runs, not added speculatively.
CREATE INDEX idx_orders_customer   ON orders(customer_id);
CREATE INDEX idx_orders_date       ON orders(order_date);
CREATE INDEX idx_order_items_order ON order_items(order_id);
CREATE INDEX idx_order_items_prod  ON order_items(product_id);
