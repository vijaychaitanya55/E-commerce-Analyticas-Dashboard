-- ============================================================
-- Analytical queries for the e-commerce dashboard
-- ============================================================
-- Grouped by technique, matching what's on the resume: joins,
-- aggregations, and window functions. Each query is used directly by
-- app.py (see load_*() functions in the Pandas pipeline section).
-- ============================================================

USE ecommerce_analytics;

-- ------------------------------------------------------------
-- 1. JOINS + AGGREGATION: monthly revenue trend
-- ------------------------------------------------------------
-- Revenue only counts 'completed' orders — cancelled/returned orders
-- have order_items rows too (the customer did select products), but
-- including them would overstate real revenue. This is a common real
-- -world gotcha worth mentioning in an interview: the fact table having
-- a row doesn't mean the row should count toward every metric.
SELECT
    DATE_FORMAT(o.order_date, '%Y-%m') AS month,
    SUM(oi.quantity * oi.unit_price)   AS revenue,
    COUNT(DISTINCT o.order_id)         AS order_count
FROM orders o
JOIN order_items oi ON oi.order_id = o.order_id
WHERE o.status = 'completed'
GROUP BY month
ORDER BY month;


-- ------------------------------------------------------------
-- 2. WINDOW FUNCTION: month-over-month revenue growth
-- ------------------------------------------------------------
-- LAG() looks at the PREVIOUS row in the same result set (ordered by
-- month) without a self-join. This is the textbook use case for window
-- functions: comparing a row to a neighboring row while still returning
-- one row per month.
WITH monthly_revenue AS (
    SELECT
        DATE_FORMAT(o.order_date, '%Y-%m') AS month,
        SUM(oi.quantity * oi.unit_price)   AS revenue
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.status = 'completed'
    GROUP BY month
)
SELECT
    month,
    revenue,
    LAG(revenue) OVER (ORDER BY month) AS prev_month_revenue,
    ROUND(
        100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
        / LAG(revenue) OVER (ORDER BY month), 1
    ) AS pct_growth
FROM monthly_revenue
ORDER BY month;


-- ------------------------------------------------------------
-- 3. WINDOW FUNCTION: running (cumulative) revenue total
-- ------------------------------------------------------------
-- SUM() OVER (ORDER BY ...) with no PARTITION BY accumulates across the
-- whole result set — this is what powers a cumulative-revenue line
-- chart without any application-side loop.
WITH monthly_revenue AS (
    SELECT
        DATE_FORMAT(o.order_date, '%Y-%m') AS month,
        SUM(oi.quantity * oi.unit_price)   AS revenue
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.status = 'completed'
    GROUP BY month
)
SELECT
    month,
    revenue,
    SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue
FROM monthly_revenue
ORDER BY month;


-- ------------------------------------------------------------
-- 4. JOINS + AGGREGATION + WINDOW FUNCTION: top products per category
-- ------------------------------------------------------------
-- RANK() PARTITION BY category resets the ranking for each category, so
-- this answers "top 3 products WITHIN EACH category" in one query,
-- rather than one global top-N that a couple of categories would
-- dominate.
WITH product_revenue AS (
    SELECT
        p.product_id,
        p.product_name,
        p.category,
        SUM(oi.quantity * oi.unit_price) AS revenue
    FROM order_items oi
    JOIN orders o   ON o.order_id = oi.order_id
    JOIN products p ON p.product_id = oi.product_id
    WHERE o.status = 'completed'
    GROUP BY p.product_id, p.product_name, p.category
),
ranked AS (
    SELECT
        *,
        RANK() OVER (PARTITION BY category ORDER BY revenue DESC) AS rank_in_category
    FROM product_revenue
)
SELECT product_id, product_name, category, revenue, rank_in_category
FROM ranked
WHERE rank_in_category <= 3
ORDER BY category, rank_in_category;


-- ------------------------------------------------------------
-- 5. JOINS + AGGREGATION: revenue and order count by category
-- ------------------------------------------------------------
SELECT
    p.category,
    SUM(oi.quantity * oi.unit_price) AS revenue,
    COUNT(DISTINCT o.order_id)       AS order_count,
    SUM(oi.quantity)                 AS units_sold
FROM order_items oi
JOIN orders o   ON o.order_id = oi.order_id
JOIN products p ON p.product_id = oi.product_id
WHERE o.status = 'completed'
GROUP BY p.category
ORDER BY revenue DESC;


-- ------------------------------------------------------------
-- 6. CTE + WINDOW FUNCTION: RFM customer segmentation
-- ------------------------------------------------------------
-- Classic Recency/Frequency/Monetary segmentation:
--   Recency  = days since the customer's last order (lower = better)
--   Frequency = number of completed orders
--   Monetary  = total amount spent
-- NTILE(4) splits customers into quartiles for each dimension —
-- quartile 4 = best (most recent / most frequent / highest spend).
-- Combining the three quartile scores into one label is what turns raw
-- numbers into an actionable "Champions vs At-risk" segment.
WITH customer_stats AS (
    SELECT
        c.customer_id,
        c.country,
        DATEDIFF(CURDATE(), MAX(o.order_date))    AS recency_days,
        COUNT(DISTINCT o.order_id)                AS frequency,
        SUM(oi.quantity * oi.unit_price)           AS monetary
    FROM customers c WHERE c.customer_id!=0
    JOIN orders o       ON o.customer_id = c.customer_id AND o.status = 'completed'
    JOIN order_items oi ON oi.order_id = o.order_id
    GROUP BY c.customer_id, c.country
),
scored AS (
    SELECT
        *,
        NTILE(4) OVER (ORDER BY recency_days DESC) AS recency_score,   -- lower days -> higher score
        NTILE(4) OVER (ORDER BY frequency ASC)      AS frequency_score,
        NTILE(4) OVER (ORDER BY monetary ASC)       AS monetary_score
    FROM customer_stats
)
SELECT
    customer_id,
    country,
    recency_days,
    frequency,
    monetary,
    recency_score + frequency_score + monetary_score AS rfm_total,
    CASE
        WHEN recency_score + frequency_score + monetary_score >= 10 THEN 'Champions'
        WHEN recency_score + frequency_score + monetary_score >= 7  THEN 'Loyal customers'
        WHEN recency_score + frequency_score + monetary_score >= 4  THEN 'At risk'
        ELSE 'Lost'
    END AS segment
FROM scored
ORDER BY rfm_total DESC;


-- ------------------------------------------------------------
-- 7. JOINS + AGGREGATION: top customers by lifetime value
-- ------------------------------------------------------------
SELECT
    c.customer_id,
    c.country,
    COUNT(DISTINCT o.order_id)       AS total_orders,
    SUM(oi.quantity * oi.unit_price) AS lifetime_value
FROM customers c
JOIN orders o       ON o.customer_id = c.customer_id AND o.status = 'completed'
JOIN order_items oi ON oi.order_id = o.order_id
WHERE c.customer_id != 0
GROUP BY c.customer_id, c.full_name, c.state
ORDER BY lifetime_value DESC
LIMIT 20;
