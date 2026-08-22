# E-commerce Analytics Dashboard

A SQL + Python analytics dashboard built on the real **UCI "Online
Retail" dataset** — a UK-based online gift retailer's actual
transaction log, Dec 2010–Dec 2011 (~540K raw rows). MySQL handles
storage and analytical queries (joins, aggregations, window
functions), Pandas cleans and transforms the data, and Streamlit
renders the interactive dashboard.

## Architecture
database/
schema.sql -- MySQL DDL: customers, products, orders, order_items
categorize.py -- keyword-based product categorizer (the source
data has no category column)
load_real_data.py -- downloads the real dataset, cleans it, and
loads it into MySQL
queries.sql -- the analytical queries (documented)
app.py -- Streamlit dashboard: runs queries, cleans with
Pandas, renders KPIs and charts


## Why this schema doesn't match a typical synthetic e-commerce schema

The source data is a real, anonymized retailer export, so the schema
reflects what's actually in it:

- **No customer names or emails** — only an anonymized `customer_id`
  and `country`. Real datasets strip PII before release.
- **No product category column** — only a free-text description
  (e.g. `"WHITE HANGING HEART T-LIGHT HOLDER"`). Categories are
  *derived* from keyword rules in `categorize.py`.
- **`products.avg_unit_price` is an average, not a fixed price** —
  the same product sold at different prices across the year, so
  there's no single "correct" price to store as a static field. The
  real price paid on each transaction lives in `order_items.unit_price`
  instead.
- **`customer_id = 0` is a placeholder** — about 25% of raw rows have
  no CustomerID at all. Rather than dropping that revenue, those rows
  are kept under a placeholder customer, but explicitly excluded from
  customer-level queries (RFM segmentation, top-customers) with
  `WHERE customer_id != 0` — otherwise that placeholder would appear
  as one enormous fake "customer."

## 1. Install MySQL (Windows)

Download **MySQL Community Server** from
https://dev.mysql.com/downloads/mysql/. Choose "Server only" or
"Developer Default", pick **Development Computer** as the config type,
and set a root password you'll remember.

If you hit a "port already in use" error during install, or the
MySQL80 Windows service won't start later, you can always start the
server manually instead:
```powershell
"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe" --defaults-file="C:\ProgramData\MySQL\MySQL Server 8.0\my.ini" --console
```
Leave that window open and running; use MySQL normally from any other
terminal while it's up.

## 2. Create the database and a dedicated user

```powershell
mysql -u root -p
```
```sql
CREATE USER 'dashboard_user'@'localhost' IDENTIFIED BY 'dashboard_pass';
GRANT ALL PRIVILEGES ON ecommerce_analytics.* TO 'dashboard_user'@'localhost';
FLUSH PRIVILEGES;
EXIT;
```

## 3. Apply the schema

```powershell
Get-Content database\schema.sql | mysql -u root -p
```
(PowerShell doesn't support `<` redirection the way cmd.exe does —
`Get-Content ... | mysql` is the PowerShell-native equivalent.)

## 4. Install dependencies and load the real data

```powershell
pip install -r requirements.txt
python database\load_real_data.py
```
This downloads the ~45MB dataset from a public GitHub mirror, cleans
it (drops duplicates, filters non-product codes, normalizes stock code
casing, strips non-numeric invoice IDs), derives product categories,
and loads ~531K order line items into MySQL. Expect this to take a
few minutes — most of the time is the final `order_items` insert.

## 5. Run the dashboard

```powershell
streamlit run app.py
```

## What each analytical technique demonstrates

- **Joins**: every query joins `order_items` outward to `orders`
  and/or `products` — `order_items` is the fact table.
- **Aggregations**: `SUM`, `COUNT`, `GROUP BY` for revenue, order
  counts, and units sold at various grains.
- **Window functions**: `LAG()` for month-over-month growth,
  `SUM() OVER (ORDER BY ...)` for a running total, `RANK() PARTITION BY`
  for top products within each category, and `NTILE(4)` (three times)
  for RFM customer segmentation.

See `database/queries.sql` for the full, commented queries.

## Known data-quality decisions worth explaining in an interview

- Revenue queries filter `WHERE status = 'completed'` — cancelled
  orders have real rows in `order_items` too, but shouldn't count as
  revenue.
- `StockCode` is uppercased during cleaning — MySQL's default
  `UNIQUE` constraint is case-insensitive, but pandas string
  comparisons are case-sensitive, so `"15056bl"` and `"15056BL"` would
  otherwise become two different "products" in the pipeline while
  MySQL sees them as one.
- ~43% of products fall into a "General" category — the keyword
  classifier is deliberately simple and doesn't chase every possible
  product type; this is a defensible, explainable limitation rather
  than an attempt at perfect categorization.