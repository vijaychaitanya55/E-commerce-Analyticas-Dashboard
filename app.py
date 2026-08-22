"""
E-commerce Analytics Dashboard â€” Streamlit edition.

Architecture: MySQL does the heavy aggregation (joins, GROUP BY, window
functions â€” see database/queries.sql), and this file is the Pandas
pipeline layer on top: pulling query results into DataFrames, cleaning
types (MySQL returns DECIMAL as Python Decimal, which plots/arithmetic
don't like), deriving a couple of extra columns pandas is a better fit
for than SQL (rolling averages), and feeding everything to the UI.

Run with:  streamlit run app.py
"""

import decimal

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine

st.set_page_config(page_title="E-commerce Analytics Dashboard", layout="wide")

DB_CONFIG = {
    "host": "localhost",
    "user": "dashboard_user",
    "password": "dashboard_pass",
    "database": "ecommerce_analytics",
}

# ---------- theme (kept consistent with the other two projects) ----------
BG = "#0f1419"
PANEL = "#161b22"
BORDER = "#253044"
TEXT_MUTED = "#8b98a8"
ACCENT = "#3fb68b"
ACCENT2 = "#7c5cfc"

st.markdown(
    f"""
    <style>
    .stApp {{ background-color: {BG}; }}
    section[data-testid="stSidebar"] {{ background-color: {PANEL}; border-right: 1px solid {BORDER}; }}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_connection():
    uri = (
        f"mysql+mysqlconnector://{DB_CONFIG['user']}:{DB_CONFIG['password']}"
        f"@{DB_CONFIG['host']}/{DB_CONFIG['database']}"
    )
    return create_engine(uri)


@st.cache_data(ttl=300)
def run_query(sql: str, params: tuple = ()) -> pd.DataFrame:
    conn = get_connection()
    return pd.read_sql(sql, conn, params=params)


# ================= Pandas pipeline: clean + transform =================
# MySQL DECIMAL columns come back as Python Decimal via mysql-connector,
# which breaks with matplotlib/streamlit charting and numpy math. This
# is the actual "clean and transform data" step from the resume bullet
# â€” not cosmetic, the dashboard is broken without it.

def clean_decimal_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in df.columns:
        if df[col].dtype == object:
            sample = df[col].dropna()
            if len(sample) and isinstance(sample.iloc[0], decimal.Decimal):
                df[col] = df[col].astype(float)
    return df


@st.cache_data(ttl=300)
def load_monthly_trend() -> pd.DataFrame:
    sql = """
        SELECT
            DATE_FORMAT(o.order_date, '%Y-%m') AS month,
            SUM(oi.quantity * oi.unit_price)   AS revenue,
            COUNT(DISTINCT o.order_id)         AS order_count
        FROM orders o
        JOIN order_items oi ON oi.order_id = o.order_id
        WHERE o.status = 'completed'
        GROUP BY month
        ORDER BY month
    """
    df = clean_decimal_columns(run_query(sql))
    df["month_dt"] = pd.to_datetime(df["month"])
    # Pandas-side transform: 3-month rolling average, deliberately NOT
    # computed in SQL â€” a rolling window over a small aggregated result
    # is simpler and clearer to express in pandas than as a second SQL
    # window-function pass.
    df["revenue_3mo_avg"] = df["revenue"].rolling(window=3, min_periods=1).mean()
    df["cumulative_revenue"] = df["revenue"].cumsum()
    df["pct_growth"] = df["revenue"].pct_change().round(3) * 100
    return df


@st.cache_data(ttl=300)
def load_category_revenue() -> pd.DataFrame:
    sql = """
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
        ORDER BY revenue DESC
    """
    return clean_decimal_columns(run_query(sql))


@st.cache_data(ttl=300)
def load_top_products_per_category() -> pd.DataFrame:
    sql = """
        WITH product_revenue AS (
            SELECT
                p.product_id, p.product_name, p.category,
                SUM(oi.quantity * oi.unit_price) AS revenue
            FROM order_items oi
            JOIN orders o   ON o.order_id = oi.order_id
            JOIN products p ON p.product_id = oi.product_id
            WHERE o.status = 'completed'
            GROUP BY p.product_id, p.product_name, p.category
        ),
        ranked AS (
            SELECT *, RANK() OVER (PARTITION BY category ORDER BY revenue DESC) AS rank_in_category
            FROM product_revenue
        )
        SELECT product_id, product_name, category, revenue, rank_in_category
        FROM ranked WHERE rank_in_category <= 3
        ORDER BY category, rank_in_category
    """
    return clean_decimal_columns(run_query(sql))


@st.cache_data(ttl=300)
def load_customer_segments() -> pd.DataFrame:
    sql = """
        WITH customer_stats AS (
            SELECT
                c.customer_id, c.country,
                DATEDIFF(CURDATE(), MAX(o.order_date)) AS recency_days,
                COUNT(DISTINCT o.order_id)              AS frequency,
                SUM(oi.quantity * oi.unit_price)        AS monetary
            FROM customers c
            JOIN orders o       ON o.customer_id = c.customer_id AND o.status = 'completed'
            JOIN order_items oi ON oi.order_id = o.order_id
            WHERE c.customer_id != 0
            GROUP BY c.customer_id, c.country
        ),
        scored AS (
            SELECT *,
                NTILE(4) OVER (ORDER BY recency_days DESC) AS recency_score,
                NTILE(4) OVER (ORDER BY frequency ASC)      AS frequency_score,
                NTILE(4) OVER (ORDER BY monetary ASC)       AS monetary_score
            FROM customer_stats
        )
        SELECT customer_id, country, recency_days, frequency, monetary,
            recency_score + frequency_score + monetary_score AS rfm_total,
            CASE
                WHEN recency_score + frequency_score + monetary_score >= 10 THEN 'Champions'
                WHEN recency_score + frequency_score + monetary_score >= 7  THEN 'Loyal customers'
                WHEN recency_score + frequency_score + monetary_score >= 4  THEN 'At risk'
                ELSE 'Lost'
            END AS segment
        FROM scored
        ORDER BY rfm_total DESC
    """
    return clean_decimal_columns(run_query(sql))


@st.cache_data(ttl=300)
def load_top_customers() -> pd.DataFrame:
    sql = """
        SELECT
            c.customer_id, c.country,
            COUNT(DISTINCT o.order_id)       AS total_orders,
            SUM(oi.quantity * oi.unit_price) AS lifetime_value
        FROM customers c
        JOIN orders o       ON o.customer_id = c.customer_id AND o.status = 'completed'
        JOIN order_items oi ON oi.order_id = o.order_id
        WHERE c.customer_id != 0
        GROUP BY c.customer_id, c.country
        ORDER BY lifetime_value DESC
        LIMIT 20
    """
    return clean_decimal_columns(run_query(sql))


# ================= UI =================
st.title("E-commerce Analytics Dashboard")

trend = load_monthly_trend()
category_rev = load_category_revenue()
top_products = load_top_products_per_category()
segments = load_customer_segments()
top_customers = load_top_customers()

# ---------- KPI row ----------
total_revenue = trend["revenue"].sum()
total_orders = int(trend["order_count"].sum())
avg_order_value = total_revenue / total_orders if total_orders else 0
active_customers = segments["customer_id"].nunique()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total revenue", f"£{total_revenue:,.0f}")
k2.metric("Total orders", f"{total_orders:,}")
k3.metric("Avg order value", f"£{avg_order_value:,.2f}")
k4.metric("Active customers", f"{active_customers:,}")

tab_trends, tab_products, tab_customers = st.tabs(["Sales Trends", "Products", "Customers"])

with tab_trends:
    st.subheader("Monthly revenue (with 3-month rolling average)")
    chart_df = trend.set_index("month_dt")[["revenue", "revenue_3mo_avg"]]
    chart_df.columns = ["Revenue", "3-month avg"]
    st.line_chart(chart_df, color=[ACCENT, ACCENT2])

    st.subheader("Cumulative revenue")
    st.area_chart(trend.set_index("month_dt")["cumulative_revenue"])

    st.subheader("Month-over-month growth %")
    growth_df = trend.dropna(subset=["pct_growth"]).set_index("month_dt")["pct_growth"]
    st.bar_chart(growth_df)

with tab_products:
    st.subheader("Revenue by category")
    st.bar_chart(category_rev.set_index("category")["revenue"])

    st.subheader("Category summary")
    st.dataframe(category_rev, width='stretch', hide_index=True)

    st.subheader("Top 3 products within each category")
    st.dataframe(top_products, width='stretch', hide_index=True)

with tab_customers:
    st.subheader("Customer segments (RFM analysis)")
    seg_counts = segments["segment"].value_counts()
    sc1, sc2 = st.columns([1, 2])
    with sc1:
        st.dataframe(seg_counts.rename("customers"), width='stretch')
    with sc2:
        st.bar_chart(seg_counts)

    st.caption(
        "Segments are built from Recency (days since last order), Frequency "
        "(order count), and Monetary (total spend), each split into quartiles "
        "and summed â€” the classic RFM approach."
    )

    st.subheader("Top 20 customers by lifetime value")
    st.dataframe(top_customers, width='stretch', hide_index=True)

