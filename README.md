# Customer Purchase Behavior Analysis
CS 7050 · Chandini Ramichetty

The pipeline loads line-level data from the UCI Online Retail workbook into a SQLite star schema and analyzes gross sales, customer segments, and product baskets.

## Reproduce the analysis

1. Download and unzip the [UCI Online Retail dataset](https://archive.ics.uci.edu/dataset/352/online+retail).
2. From this directory, run the commands below with Python 3.10 or newer.

```sh
python -m pip install -r requirements.txt
python analyze.py "Online Retail.xlsx"
```

The results directory contains the warehouse, CSV tables, three PNG charts, and a JSON summary. The workbook and generated warehouse are excluded from version control. The example output from the full run is in the examples directory.

## Warehouse queries

Open results/retail.sqlite in any SQLite client. The fact table has one row per retained source line. Customer ID 0 represents an unknown customer. Monetary fields ending in _mills are thousandths of a pound.

```sql
SELECT * FROM monthly_sales ORDER BY month;
SELECT * FROM country_sales ORDER BY gross_gbp DESC LIMIT 5;
SELECT * FROM product_sales ORDER BY gross_gbp DESC LIMIT 5;
PRAGMA foreign_key_check;
```

Customer segmentation evaluates K-means with k = 2 through 6 on log-transformed, standardized RFM. Basket mining counts co-occurring merchandise SKU pairs once per invoice and scores both rule directions. See analyze.py for the filtering and thresholds.

Dataset attribution: Chen, D. (2015). Online Retail. UCI Machine Learning Repository. DOI: 10.24432/C5BW33.
