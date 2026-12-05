"""Build and analyze the UCI Online Retail warehouse."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import sqlite3
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler


def analyze(source, output):
    output.mkdir(parents=True, exist_ok=True)
    raw = pd.read_excel(source, dtype={"InvoiceNo": str, "StockCode": str})
    sales = raw.drop_duplicates().copy()
    audit = {"source": len(raw), "duplicates": len(raw) - len(sales)}
    for reason, valid in [
        ("cancellations", ~sales.InvoiceNo.str.upper().str.startswith("C", na=False)),
        ("nonpositive_quantity_or_price", sales.Quantity.gt(0) & sales.UnitPrice.gt(0)),
    ]:
        before = len(sales)
        sales = sales.loc[valid].copy()
        audit[reason] = before - len(sales)
    sales["customer_id"] = sales.CustomerID.fillna(0).astype(int)
    sales["sale_date"] = sales.InvoiceDate.dt.strftime("%Y-%m-%d")
    # Preserve fractional pennies present in the source.
    sales["unit_mills"] = (sales.UnitPrice * 1000).round().astype(int)
    sales["amount_mills"] = sales.Quantity * sales.unit_mills
    sales = sales.rename(columns={"InvoiceNo":"invoice", "StockCode":"product_id",
                                  "Description":"description", "Quantity":"quantity", "Country":"country"})
    products = (sales.dropna(subset=["description"]).sort_values("InvoiceDate")
                .drop_duplicates("product_id", keep="last").set_index("product_id").description)
    audit["sales_lines"] = len(sales)
    audit["anonymous_lines"] = int(sales.customer_id.eq(0).sum())
    monthly, countries, top_products = warehouse(sales, products, output)
    rfm, scores, profiles, observation = segment(sales)
    rules, basket_count = baskets(sales, products)
    for name, frame in {"monthly_sales": monthly, "country_sales": countries,
                        "product_sales": top_products, "customers": rfm,
                        "cluster_profiles": profiles, "basket_rules": rules}.items():
        frame.to_csv(output / f"{name}.csv", index=False)
    summary = dict(audit=audit, invoices=int(sales.invoice.nunique()),
                   gross_gbp=float(sales.amount_mills.sum()/1000), customers=len(rfm),
                   scores=scores, observation=observation, baskets=basket_count,
                   rule_count=len(rules), monthly=monthly.to_dict("records"),
                   countries=countries.head(5).to_dict("records"),
                   products=top_products.head(5).to_dict("records"),
                   profiles=profiles.to_dict("records"), rules=rules.head(5).to_dict("records"))
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for name, frame, labels, values, title, axis in [
        ("monthly", monthly, "month", "gross_gbp", "Monthly gross sales", "GBP"),
        ("clusters", profiles, "cluster", "customers", "Customer segment sizes", "Customers"),
        ("baskets", rules.head(5), "pair", "lift", "Top directional basket rules", "Lift"),
    ]:
        fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
        ax.bar(frame[labels].astype(str), frame[values], color="#087F8C")
        ax.set(title=title, ylabel=axis)
        ax.tick_params(axis="x", rotation=35)
        ax.spines[["top", "right"]].set_visible(False)
        fig.savefig(output / f"{name}.png", dpi=145)
        plt.close(fig)


def warehouse(sales, products, output):
    path = output / "retail.sqlite"
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    sql = Path(__file__).with_name("warehouse.sql").read_text()
    with sqlite3.connect(temporary) as db:
        db.executescript(sql)
        dimensions = {
            "dim_customer": sales[["customer_id"]].drop_duplicates(),
            "dim_country": sales[["country"]].drop_duplicates(),
            "dim_date": sales[["sale_date"]].drop_duplicates().assign(
                month=lambda frame: frame.sale_date.str.slice(0, 7)),
            "dim_product": sales[["product_id"]].drop_duplicates().assign(
                description=lambda frame: frame.product_id.map(products).fillna("Unknown description")),
        }
        for table, frame in dimensions.items():
            frame.to_sql(table, db, if_exists="append", index=False)
        columns = ["invoice", "customer_id", "country", "sale_date", "product_id",
                   "quantity", "unit_mills", "amount_mills"]
        sales[columns].to_sql("fact_sales", db, if_exists="append", index=False)
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
        assert db.execute("SELECT COUNT(*), SUM(amount_mills) FROM fact_sales").fetchone() == (
            len(sales), int(sales.amount_mills.sum()))
        frames = [pd.read_sql_query(f"SELECT * FROM {view} ORDER BY {order}", db)
                  for view, order in [("monthly_sales","month"),
                                      ("country_sales","gross_gbp DESC, country"),
                                      ("product_sales","gross_gbp DESC, product_id")]]
    db.close()
    temporary.replace(path)
    return frames


def segment(sales):
    known = sales.loc[sales.customer_id.ne(0)]
    cutoff = sales.InvoiceDate.max().normalize() + pd.Timedelta(days=1)
    rfm = known.groupby("customer_id", as_index=False).agg(
        last_purchase=("InvoiceDate","max"), frequency=("invoice","nunique"),
        monetary=("amount_mills","sum"))
    rfm["recency"] = (cutoff - rfm.pop("last_purchase").dt.normalize()).dt.days
    rfm["monetary"] /= 1000
    features = StandardScaler().fit_transform(np.log1p(rfm[["recency","frequency","monetary"]]))
    models = {k: KMeans(n_clusters=k, n_init=20, random_state=42).fit(features)
              for k in range(2, 7)}
    scores = {k: round(float(silhouette_score(features, model.labels_)), 5)
              for k, model in models.items()}
    rfm["cluster"] = models[max(scores, key=scores.get)].labels_ + 1
    profiles = rfm.groupby("cluster", as_index=False).agg(
        customers=("customer_id","size"), median_recency=("recency","median"),
        median_frequency=("frequency","median"), median_gbp=("monetary","median"))
    return rfm, scores, profiles, cutoff.strftime("%Y-%m-%d")


def baskets(sales, products):
    # Merchandise SKUs follow the five-digit pattern with optional letter suffixes.
    lines = sales.loc[sales.product_id.str.fullmatch(r"\d{5}[A-Za-z]*", na=False)]
    invoice_items = lines.groupby("invoice").product_id.agg(lambda values: set(values))
    total = len(invoice_items)
    singles = Counter(code for items in invoice_items for code in items)
    frequent = {code for code, count in singles.items() if count / total >= 0.005}
    pairs = Counter(pair for items in invoice_items
                    for pair in combinations(sorted(items & frequent), 2))
    rules = []
    for (first, second), count in pairs.items():
        support = count / total
        if support < 0.005:
            continue
        for antecedent, consequent in [(first, second), (second, first)]:
            confidence = count / singles[antecedent]
            lift = confidence / (singles[consequent] / total)
            if confidence >= 0.30 and lift > 1:
                rules.append(dict(pair=f"{antecedent} → {consequent}", antecedent=antecedent,
                                  consequent=consequent, antecedent_name=products.get(antecedent, ""),
                                  consequent_name=products.get(consequent, ""), joint_invoices=count,
                                  support=support, confidence=confidence, lift=lift))
    return (pd.DataFrame(rules).sort_values(["lift","support","pair"], ascending=[False,False,True])
            .reset_index(drop=True), total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    analyze(args.workbook, args.output)
