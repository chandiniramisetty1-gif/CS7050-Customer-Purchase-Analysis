PRAGMA foreign_keys = ON;
CREATE TABLE dim_customer (customer_id INTEGER PRIMARY KEY);
CREATE TABLE dim_country (country TEXT PRIMARY KEY);
CREATE TABLE dim_date (sale_date TEXT PRIMARY KEY, month TEXT NOT NULL);
CREATE TABLE dim_product (product_id TEXT PRIMARY KEY, description TEXT NOT NULL);
CREATE TABLE fact_sales (
    line_id INTEGER PRIMARY KEY,
    invoice TEXT NOT NULL,
    customer_id INTEGER NOT NULL REFERENCES dim_customer,
    country TEXT NOT NULL REFERENCES dim_country,
    sale_date TEXT NOT NULL REFERENCES dim_date,
    product_id TEXT NOT NULL REFERENCES dim_product,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_mills INTEGER NOT NULL CHECK (unit_mills > 0),
    amount_mills INTEGER NOT NULL CHECK (amount_mills = quantity * unit_mills)
);
CREATE INDEX ix_sales_date ON fact_sales(sale_date);
CREATE INDEX ix_sales_customer ON fact_sales(customer_id);
CREATE INDEX ix_sales_product ON fact_sales(product_id);
CREATE VIEW monthly_sales AS
SELECT d.month, COUNT(DISTINCT f.invoice) AS invoices, SUM(f.amount_mills)/1000.0 AS gross_gbp
FROM fact_sales f JOIN dim_date d USING (sale_date) GROUP BY d.month;
CREATE VIEW country_sales AS
SELECT c.country, COUNT(DISTINCT f.invoice) AS invoices, SUM(f.amount_mills)/1000.0 AS gross_gbp
FROM fact_sales f JOIN dim_country c USING (country) GROUP BY c.country;
CREATE VIEW product_sales AS
SELECT p.product_id, p.description, SUM(f.quantity) AS units, SUM(f.amount_mills)/1000.0 AS gross_gbp
FROM fact_sales f JOIN dim_product p USING (product_id) GROUP BY p.product_id, p.description;
