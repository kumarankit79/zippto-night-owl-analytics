"""Core SQL analytics, all 12 business questions, unit economics, and customer/trend analysis."""

from __future__ import annotations

import json
import duckdb
import numpy as np
import pandas as pd

from src.config import (
    DATA_PROCESSED_DIR,
    DB_PATH,
    OUTPUTS_DIR,
    REPORTS_DIR,
    SQL_DIR,
    load_cost_sheet,
)

# SQL queries answering all 12 business questions from questions.md
SQL_QUERIES: dict[str, tuple[str, str, str]] = {
    "Q01": (
        "q01_delivered_orders.sql",
        "How many delivered orders are there after cleaning (all 16 weeks)?",
        """SELECT COUNT(*) AS delivered_orders_all_16_weeks
FROM orders_delivered;""",
    ),
    "Q02": (
        "q02_net_gmv_by_city.sql",
        "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        """SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refund_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY city
ORDER BY net_gmv_inr DESC;""",
    ),
    "Q03": (
        "q03_night_order_share.sql",
        "What share of orders since launch are night orders (%)?",
        """SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct
FROM orders_delivered
WHERE since_launch = TRUE;""",
    ),
    "Q04": (
        "q04_aov_night_day.sql",
        "What is the average order value (GMV) of night orders and of day orders since launch?",
        """SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_gmv_inr,
    ROUND(MEDIAN(gmv), 2) AS median_order_value_gmv_inr,
    ROUND(AVG(net_gmv), 2) AS avg_net_gmv_inr
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    ),
    "Q05": (
        "q05_ontime_pct.sql",
        "What is the on-time % (delivered within promised minutes) for night and day orders since launch?",
        """SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    ),
    "Q06": (
        "q06_contribution_margin.sql",
        "What is the contribution margin per order for night and day orders since launch (incl. all night store-nights)?",
        """WITH order_econ AS (
    SELECT
        day_part,
        COUNT(*) AS orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(allocated_night_store_cost) AS allocated_store_cost
    FROM orders_delivered
    WHERE since_launch = TRUE
    GROUP BY day_part
),
store_fixed AS (
    SELECT SUM(store_night_cost) AS total_store_night_cost
    FROM store_nights
)
SELECT
    o.day_part,
    o.orders,
    ROUND(o.total_net_revenue / o.orders, 2) AS net_revenue_per_order,
    ROUND(o.total_rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.total_packaging_cost / o.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost / o.orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND((o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost ELSE 0.0 END), 2) AS total_contribution_inr,
    ROUND((o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost ELSE 0.0 END) / o.orders, 2) AS contribution_margin_per_order_inr
FROM order_econ o
CROSS JOIN store_fixed s
ORDER BY o.day_part DESC;""",
    ),
    "Q07": (
        "q07_worst_city_night_cm.sql",
        "Which city has the most negative contribution margin per night order?",
        """WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(gmv) AS total_gmv,
        SUM(delivery_fee) AS total_delivery_fee
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY city
),
city_store_costs AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(store_night_cost) AS total_store_night_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    c.city,
    c.night_orders,
    s.store_nights,
    ROUND(c.total_net_revenue / c.night_orders, 2) AS net_revenue_per_order,
    ROUND(c.total_rider_cost / c.night_orders, 2) AS rider_cost_per_order,
    ROUND(c.total_packaging_cost / c.night_orders, 2) AS packaging_cost_per_order,
    ROUND(s.total_store_night_cost / c.night_orders, 2) AS store_cost_per_order,
    ROUND(c.total_net_revenue - c.total_rider_cost - c.total_packaging_cost - s.total_store_night_cost, 2) AS total_night_cm_inr,
    ROUND((c.total_net_revenue - c.total_rider_cost - c.total_packaging_cost - s.total_store_night_cost) / c.night_orders, 2) AS cm_per_night_order_inr
FROM city_orders c
JOIN city_store_costs s ON c.city = s.city
ORDER BY cm_per_night_order_inr ASC;""",
    ),
    "Q08": (
        "q08_night_repeat_rate.sql",
        "What is the night repeat rate (% of night customers with 2+ night orders since launch)?",
        """WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct,
    ROUND(AVG(night_orders), 2) AS avg_night_orders_per_night_customer
FROM cust_night;""",
    ),
    "Q09": (
        "q09_refund_rate.sql",
        "What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?",
        """SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN has_refund THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(100.0 * AVG(CASE WHEN has_refund THEN 1.0 ELSE 0.0 END), 2) AS order_refund_incidence_pct,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refund_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(refund_gmv_abs) / SUM(gmv), 2) AS refund_rate_gmv_pct
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    ),
    "Q10": (
        "q10_duplicates_removed.sql",
        "How many duplicate order rows did you remove?",
        """SELECT
    CAST(MAX(CASE WHEN metric = 'duplicates_removed_total' THEN value END) AS BIGINT) AS duplicates_removed_total,
    CAST(MAX(CASE WHEN metric = 'raw_exact_duplicate_rows' THEN value END) AS BIGINT) AS exact_raw_duplicates,
    CAST(MAX(CASE WHEN metric = 'cross_system_or_spelling_dupes_removed' THEN value END) AS BIGINT) AS cross_system_or_spelling_dupes,
    (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders_raw) AS sql_raw_duplicate_order_id_excess
FROM data_quality_metrics;""",
    ),
    "Q11": (
        "q11_utc_timestamps.sql",
        "How many raw rows have timestamps stamped in UTC?",
        """SELECT
    COUNT(*) AS utc_timestamp_rows_raw,
    (SELECT COUNT(*) FROM orders_raw) AS total_raw_rows,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders_raw), 2) AS utc_share_pct
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR CAST(created_at AS VARCHAR) LIKE '%Z';""",
    ),
    "Q12": (
        "q12_experiment_lift.sql",
        "Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.",
        """WITH grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(CAST(night_orders AS DOUBLE)) AS night_orders_per_user,
        SUM(CASE WHEN is_night_user THEN 1 ELSE 0 END) AS converted_users,
        100.0 * AVG(CASE WHEN is_night_user THEN 1.0 ELSE 0.0 END) AS conversion_rate_pct
    FROM customers_enriched
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_assigned_user,
    converted_users,
    ROUND(conversion_rate_pct, 2) AS conversion_rate_pct,
    ROUND(
        100.0 * (
            night_orders_per_user
            / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ()
            - 1.0
        ),
        2
    ) AS pct_lift_vs_control
FROM grp
ORDER BY experiment_group DESC;""",
    ),
}


def write_sql_files() -> None:
    """Save individual SQL files and combined all_queries.sql into sql/."""
    combined = [
        "-- Zippto Night Owl Analytics: All 12 Business Questions (DuckDB SQL)",
        "-- Definitions: Night = 00:00-04:00 IST | Since launch = >= 2026-09-28 00:00 IST",
        "",
    ]
    for qid, (filename, question, sql) in SQL_QUERIES.items():
        header = f"-- {qid}: {question}\n"
        (SQL_DIR / filename).write_text(header + sql + "\n", encoding="utf-8")
        combined.append(header + sql + "\n")
    (SQL_DIR / "all_queries.sql").write_text("\n".join(combined), encoding="utf-8")


def run_all_12_questions() -> dict[str, pd.DataFrame]:
    """Execute all 12 SQL queries on DuckDB, save CSV + Markdown summaries, and return dict of DataFrames."""
    write_sql_files()
    con = duckdb.connect(str(DB_PATH), read_only=True)
    results: dict[str, pd.DataFrame] = {}
    summary_rows = []
    try:
        for qid, (filename, question, sql) in SQL_QUERIES.items():
            res = con.execute(sql).df()
            results[qid] = res
            answer_str = _format_short_answer(qid, res)
            summary_rows.append({
                "question_id": qid,
                "question": question,
                "answer_summary": answer_str,
                "sql_file": f"sql/{filename}",
            })
            # Save detailed multi-row output for inspection
            res.to_csv(OUTPUTS_DIR / f"{qid.lower()}_result.csv", index=False)
    finally:
        con.close()

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(OUTPUTS_DIR / "answers_12_questions.csv", index=False)
    _write_answers_markdown(summary_rows, results, REPORTS_DIR / "answers_12_questions.md")
    return results


def _format_short_answer(qid: str, df: pd.DataFrame) -> str:
    if qid == "Q01":
        return f"{int(df['delivered_orders_all_16_weeks'].iloc[0]):,} delivered orders"
    if qid == "Q02":
        parts = [f"#{int(r.city_rank)} {r.city}: ₹{r.net_gmv_inr:,.2f}" for r in df.itertuples()]
        return " | ".join(parts)
    if qid == "Q03":
        r = df.iloc[0]
        return f"{r['night_order_share_pct']:.2f}% ({int(r['night_orders']):,} / {int(r['total_orders_since_launch']):,})"
    if qid == "Q04":
        return " | ".join(f"{r.day_part}: ₹{r.avg_order_value_gmv_inr:,.2f}" for r in df.itertuples())
    if qid == "Q05":
        return " | ".join(f"{r.day_part}: {r.on_time_pct:.2f}%" for r in df.itertuples())
    if qid == "Q06":
        return " | ".join(f"{r.day_part}: ₹{r.contribution_margin_per_order_inr:,.2f}/order" for r in df.itertuples())
    if qid == "Q07":
        r = df.iloc[0]
        return f"{r['city']} (₹{r['cm_per_night_order_inr']:,.2f} per night order)"
    if qid == "Q08":
        r = df.iloc[0]
        return f"{r['night_repeat_rate_pct']:.2f}% ({int(r['repeat_night_customers']):,} / {int(r['night_customers']):,})"
    if qid == "Q09":
        return " | ".join(f"{r.day_part}: {r.refund_rate_gmv_pct:.2f}% of GMV" for r in df.itertuples())
    if qid == "Q10":
        r = df.iloc[0]
        return f"{int(r['duplicates_removed_total']):,} ({int(r['exact_raw_duplicates']):,} exact + {int(r['cross_system_or_spelling_dupes']):,} cross-system/spelling)"
    if qid == "Q11":
        r = df.iloc[0]
        return f"{int(r['utc_timestamp_rows_raw']):,} rows ({r['utc_share_pct']:.2f}% of raw)"
    if qid == "Q12":
        fd = df[df["experiment_group"] == "free_delivery"].iloc[0]
        ct = df[df["experiment_group"] == "control"].iloc[0]
        return (
            f"free_delivery: {fd['night_orders_per_assigned_user']:.4f} | "
            f"control: {ct['night_orders_per_assigned_user']:.4f} | "
            f"lift: +{fd['pct_lift_vs_control']:.2f}%"
        )
    return str(df.to_dict(orient="records"))


def _write_answers_markdown(summary_rows: list[dict], results: dict[str, pd.DataFrame], out_path) -> None:
    lines = [
        "# Zippto Night Owl — Answers to All 12 Business Questions",
        "",
        "All results are generated directly by executing DuckDB SQL queries on the cleaned `zippto_analytics.duckdb` database.",
        "",
        "## Summary Table",
        "",
        "| # | Question | Answer | SQL File |",
        "|---|---|---|---|",
    ]
    for row in summary_rows:
        lines.append(f"| **{row['question_id']}** | {row['question']} | {row['answer_summary']} | `{row['sql_file']}` |")

    lines.append("")
    lines.append("## Detailed Results & SQL Queries")
    for qid, (filename, question, sql) in SQL_QUERIES.items():
        df = results[qid]
        lines.extend([
            "",
            f"### {qid}: {question}",
            "```sql",
            sql,
            "```",
            "",
            df.to_markdown(index=False),
        ])
    out_path.write_text("\n".join(lines), encoding="utf-8")


def compute_unit_economics_tables() -> dict[str, pd.DataFrame]:
    """Compute granular unit economics tables: overall, by city, by hour band, by hour, and night vs day."""
    df = pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")
    sn = pd.read_parquet(DATA_PROCESSED_DIR / "store_nights.parquet")
    cost_sheet = load_cost_sheet()

    post = df.loc[df["since_launch"]].copy()
    gm_pct = float(cost_sheet["gross_margin_on_goods"])

    def _agg_econ(sub: pd.DataFrame, group_cols: list[str], include_store_fixed: bool = False) -> pd.DataFrame:
        g = sub.groupby(group_cols, as_index=False).agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            refunded_gmv=("refund_gmv_abs", "sum"),
            net_gmv=("net_gmv", "sum"),
            discount=("discount", "sum"),
            delivery_fee=("delivery_fee", "sum"),
            net_revenue=("net_revenue", "sum"),
            net_revenue_ex_refund=("net_revenue_ex_refund", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_night_store_cost", "sum"),
            contribution_margin=("contribution_margin", "sum"),
            contribution_margin_ex_refund=("contribution_margin_ex_refund", "sum"),
            on_time_rate=("is_on_time", "mean"),
        )
        if include_store_fixed and group_cols == ["city"]:
            sc = sn.groupby("city", as_index=False).agg(
                store_nights=("store_night_cost", "count"),
                store_night_cost_full=("store_night_cost", "sum"),
            )
            g = g.merge(sc, on="city", how="left")
            g["store_night_cost_full"] = g["store_night_cost_full"].fillna(0.0)
            g["contribution_margin"] = (
                g["net_revenue"] - g["rider_cost"] - g["packaging_cost"] - g["store_night_cost_full"]
            )
        g["aov_gmv"] = g["gross_gmv"] / g["orders"]
        g["net_rev_per_order"] = g["net_revenue"] / g["orders"]
        g["rider_per_order"] = g["rider_cost"] / g["orders"]
        g["pkg_per_order"] = g["packaging_cost"] / g["orders"]
        g["store_per_order"] = g["allocated_store_cost"] / g["orders"]
        g["cm_per_order"] = g["contribution_margin"] / g["orders"]
        g["cm_ex_refund_per_order"] = g["contribution_margin_ex_refund"] / g["orders"]
        g["refund_rate_pct"] = 100.0 * g["refunded_gmv"] / g["gross_gmv"]
        g["on_time_pct"] = 100.0 * g["on_time_rate"]
        g["goods_margin_rev"] = gm_pct * (g["gross_gmv"] - g["discount"])
        return g

    overall_day_night = _agg_econ(post, ["day_part"])
    night_only = post.loc[post["is_night"]].copy()
    city_night = _agg_econ(night_only, ["city"], include_store_fixed=True).sort_values("cm_per_order")
    city_day = _agg_econ(post.loc[~post["is_night"]], ["city"]).sort_values("cm_per_order", ascending=False)
    city_daypart = _agg_econ(post, ["city", "day_part"])
    hour_band = _agg_econ(post, ["hour_band"])
    by_hour = _agg_econ(post, ["order_hour_ist", "day_part"]).sort_values("order_hour_ist")
    night_by_group = _agg_econ(night_only, ["experiment_group"])
    night_by_city_group = _agg_econ(night_only, ["city", "experiment_group"])
    night_weekly = _agg_econ(night_only, ["week_number"]).sort_values("week_number")

    # Add store-level night profitability
    store_econ = sn.groupby(["city", "store_id"], as_index=False).agg(
        store_nights=("store_night_cost", "count"),
        zero_order_nights=("is_zero_order_night", "sum"),
        night_orders=("night_orders", "sum"),
        gmv=("gmv", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        store_night_cost=("store_night_cost", "sum"),
        store_night_cm=("store_night_cm", "sum"),
    )
    store_econ["cm_per_order"] = np.where(
        store_econ["night_orders"] > 0, store_econ["store_night_cm"] / store_econ["night_orders"], np.nan
    )
    store_econ["orders_per_store_night"] = store_econ["night_orders"] / store_econ["store_nights"]

    # Breakeven calculation per city & overall (how many orders/store-night needed to break even?)
    city_night["night_orders"] = city_night["orders"]
    city_night["var_cm_per_order"] = (
        city_night["net_rev_per_order"] - city_night["rider_per_order"] - city_night["pkg_per_order"]
    )
    city_night["orders_per_store_night"] = city_night["night_orders"] / city_night["store_nights"]
    city_night["breakeven_orders_per_sn"] = np.where(
        city_night["var_cm_per_order"] > 0,
        float(cost_sheet["night_store_cost_per_store_per_night_inr"]) / city_night["var_cm_per_order"],
        np.inf,
    )

    # Save CSVs
    overall_day_night.to_csv(OUTPUTS_DIR / "unit_economics_summary.csv", index=False)
    city_night.to_csv(OUTPUTS_DIR / "unit_economics_night_by_city.csv", index=False)
    hour_band.to_csv(OUTPUTS_DIR / "unit_economics_by_hour_band.csv", index=False)
    by_hour.to_csv(OUTPUTS_DIR / "unit_economics_by_hour.csv", index=False)
    store_econ.to_csv(OUTPUTS_DIR / "unit_economics_by_store.csv", index=False)

    return {
        "overall_day_night": overall_day_night,
        "city_night": city_night,
        "city_day": city_day,
        "city_daypart": city_daypart,
        "hour_band": hour_band,
        "by_hour": by_hour,
        "night_by_group": night_by_group,
        "night_by_city_group": night_by_city_group,
        "night_weekly": night_weekly,
        "store_econ": store_econ,
    }


def compute_customer_and_trend_analysis() -> dict:
    """Descriptive analysis comparing night vs non-night users, repeat behavior, and city/weekly trends."""
    cust = pd.read_parquet(DATA_PROCESSED_DIR / "customers_enriched.parquet")
    df = pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")
    post = df.loc[df["since_launch"]].copy()

    # Night vs non-night customer comparison (descriptive — NOT causal!)
    cust_comp = cust.groupby("is_night_user", as_index=False).agg(
        customers=("customer_id", "count"),
        avg_pre_day_orders=("pre_day_orders", "mean"),
        avg_post_day_orders=("post_day_orders", "mean"),
        avg_day_order_change=("day_order_change", "mean"),
        avg_pre_day_gmv=("pre_day_gmv", "mean"),
        avg_post_day_gmv=("post_day_gmv", "mean"),
        avg_night_orders=("night_orders", "mean"),
        avg_night_gmv=("night_gmv", "mean"),
        avg_total_post_orders=("total_post_orders", "mean"),
        avg_total_post_cm=("total_post_cm", "mean"),
        avg_tenure_days=("tenure_days_at_launch", "mean"),
    )
    cust_comp["segment"] = cust_comp["is_night_user"].map({True: "Night Users (1+ night order)", False: "Non-Night Users"})

    # Night order count distribution among night customers
    night_users = cust.loc[cust["is_night_user"]].copy()
    repeat_dist = (
        night_users["night_orders"]
        .clip(upper=6)
        .value_counts()
        .sort_index()
        .reset_index()
    )
    repeat_dist.columns = ["night_order_bucket", "customers"]
    repeat_dist["label"] = repeat_dist["night_order_bucket"].apply(lambda x: "6+" if x == 6 else str(int(x)))
    repeat_dist["share_pct"] = 100.0 * repeat_dist["customers"] / len(night_users)

    # Weekly order trends (all 16 weeks)
    weekly = df.groupby(["week_number", "week_start_ist", "day_part"], as_index=False).agg(
        orders=("order_id", "count"),
        gross_gmv=("gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        contribution_margin=("contribution_margin", "sum"),
    )

    # City-wise night demand summary
    city_demand = post.loc[post["is_night"]].groupby("city", as_index=False).agg(
        night_orders=("order_id", "count"),
        unique_night_customers=("customer_id", "nunique"),
        gross_gmv=("gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        refund_rate_pct=("refund_gmv_abs", lambda s: 0.0),
        on_time_pct=("is_on_time", lambda s: 100.0 * s.mean()),
    )
    refund_city = post.loc[post["is_night"]].groupby("city").apply(
        lambda g: 100.0 * g["refund_gmv_abs"].sum() / g["gmv"].sum(), include_groups=False
    )
    city_demand["refund_rate_pct"] = city_demand["city"].map(refund_city)

    out = {
        "night_vs_non_night_users": cust_comp.to_dict(orient="records"),
        "night_repeat_distribution": repeat_dist.to_dict(orient="records"),
        "city_night_demand": city_demand.to_dict(orient="records"),
    }
    with open(OUTPUTS_DIR / "customer_analysis.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    cust_comp.to_csv(OUTPUTS_DIR / "night_vs_non_night_customers.csv", index=False)
    weekly.to_csv(OUTPUTS_DIR / "weekly_trends.csv", index=False)
    return out


if __name__ == "__main__":
    run_all_12_questions()
    compute_unit_economics_tables()
    compute_customer_and_trend_analysis()
    print("Analytics complete.")
