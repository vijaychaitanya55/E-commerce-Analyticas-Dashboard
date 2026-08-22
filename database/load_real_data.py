import pandas as pd
from categorize import categorize
import mysql.connector

URL = "https://raw.githubusercontent.com/bigb0ss/Retail-datasets/master/Online%20Retail.csv"

NON_PRODUCT_CODES = {"POST", "D", "DOT", "M", "BANK CHARGES", "CRUK", "PADS", "C2", "AMAZONFEE"}


def load_and_clean() -> pd.DataFrame:
    df = pd.read_csv(URL, encoding="latin1")

    # Drop rows with no product description at all — can't categorize or
    # even name a product with nothing to go on.
    df = df.dropna(subset=["Description"])

    # Normalize StockCode casing — MySQL's UNIQUE constraint on stock_code
    # is case-insensitive by default, but pandas groupby is case-sensitive,
    # so "15056bl" and "15056BL" would silently become two different
    # "products" in our pipeline while MySQL sees them as the same value.
    df["StockCode"] = df["StockCode"].astype(str).str.upper()

    # Drop non-positive prices (data errors / adjustment rows, not real sales)
    df = df[df["UnitPrice"] > 0]

    # Drop known non-product codes (postage, bank charges, etc. — not real products)
    df = df[~df["StockCode"].astype(str).str.upper().isin(NON_PRODUCT_CODES)]

    # Drop exact duplicate rows (export glitches)
    df = df.drop_duplicates()

    # Drop rows whose InvoiceNo isn't a real invoice number — a handful of
    # entries (like "A563185") are bad-debt adjustment records, not actual
    # product transactions, and don't fit our order_id scheme at all.
    df = df[df["InvoiceNo"].astype(str).str.lstrip("C").str.isdigit()]

    # Fill missing CustomerID with our placeholder (0), keep everything else
    df["CustomerID"] = df["CustomerID"].fillna(0).astype(int)

    return df

def build_customers(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])

    customers = (
        df.groupby("CustomerID")
        .agg(country=("Country", "first"), first_purchase_date=("InvoiceDate", "min"))
        .reset_index()
    )
    customers["first_purchase_date"] = customers["first_purchase_date"].dt.date
    return customers

def build_products(df: pd.DataFrame) -> pd.DataFrame:
    product_name = df.groupby("StockCode")["Description"].agg(
        lambda descriptions: descriptions.value_counts().idxmax()
    )
    avg_price = df.groupby("StockCode")["UnitPrice"].mean()

    products = pd.DataFrame({
        "stock_code": product_name.index,
        "product_name": product_name.values,
        "avg_unit_price": avg_price.values,
    }).reset_index(drop=True)

    products["category"] = products["product_name"].apply(categorize)
    products["product_id"] = range(1, len(products) + 1)  # assign our own IDs now
    return products

def build_orders(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["is_cancelled"] = df["InvoiceNo"].astype(str).str.startswith("C")
    df["order_id"] = df["InvoiceNo"].astype(str).str.lstrip("C").astype(int)

    orders = (
        df.groupby("order_id")
        .agg(
            customer_id=("CustomerID", "first"),
            order_date=("InvoiceDate", "first"),
            is_cancelled=("is_cancelled", "first"),
        )
        .reset_index()
    )
    orders["order_date"] = pd.to_datetime(orders["order_date"]).dt.date
    orders["status"] = orders["is_cancelled"].map({True: "cancelled", False: "completed"})
    return orders.drop(columns=["is_cancelled"])


def build_order_items(df: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["order_id"] = df["InvoiceNo"].astype(str).str.lstrip("C").astype(int)
    df["quantity"] = df["Quantity"].abs()

    merged = df.merge(products[["stock_code", "product_id"]], left_on="StockCode", right_on="stock_code")

    return merged[["order_id", "product_id", "quantity", "UnitPrice"]].rename(
        columns={"UnitPrice": "unit_price"}
    )

DB_CONFIG = {
    "host": "localhost",
    "user": "dashboard_user",
    "password": "dashboard_pass",
    "database": "ecommerce_analytics",
}


def load_into_mysql(customers, products, orders, order_items):
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()

    print("Clearing existing data...")
    for table in ("order_items", "orders", "products", "customers"):
        cursor.execute(f"DELETE FROM {table}")
    conn.commit()

    print(f"Inserting {len(customers)} customers...")
    cursor.executemany(
        "INSERT INTO customers (customer_id, country, first_purchase_date) VALUES (%s, %s, %s)",
        customers[["CustomerID", "country", "first_purchase_date"]].values.tolist(),
    )
    conn.commit()

    print(f"Inserting {len(products)} products...")
    cursor.executemany(
        "INSERT INTO products (product_id, stock_code, product_name, category, avg_unit_price) "
        "VALUES (%s, %s, %s, %s, %s)",
        products[["product_id", "stock_code", "product_name", "category", "avg_unit_price"]].values.tolist(),
    )
    conn.commit()

    print(f"Inserting {len(orders)} orders...")
    cursor.executemany(
        "INSERT INTO orders (order_id, customer_id, order_date, status) VALUES (%s, %s, %s, %s)",
        orders[["order_id", "customer_id", "order_date", "status"]].values.tolist(),
    )
    conn.commit()

    print(f"Inserting {len(order_items)} order_items...")
    cursor.executemany(
        "INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
        order_items[["order_id", "product_id", "quantity", "unit_price"]].values.tolist(),
    )
    conn.commit()

    cursor.close()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    df = load_and_clean()
    print(f"Cleaned dataset: {len(df)} rows")

    customers = build_customers(df)
    print(f"Customers table: {len(customers)} rows")

    products = build_products(df)
    print(f"Products table: {len(products)} rows")

    orders = build_orders(df)
    print(f"Orders table: {len(orders)} rows")

    order_items = build_order_items(df, products)
    print(f"Order_items table: {len(order_items)} rows")

    load_into_mysql(customers, products, orders, order_items)