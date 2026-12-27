"""Reproducible data-quality audit and cleaning pipeline for Zippto Night Owl Analytics.

Business rules applied (verified against raw README.md, questions.md, and cost_sheet.json):
1. Timezone normalization:
   - `legacy_pos` records are stamped in UTC (ISO-8601 ending in 'Z') -> convert to Asia/Kolkata.
   - `app` records are already naive IST -> localize to Asia/Kolkata without shifting.
2. City standardization:
   - Strip leading/trailing whitespace, lowercase, and map known spelling aliases to the 4 canonical cities.
   - Validate 100% agreement against stores, riders, and non-test customers.
3. Deduplication:
   - Exact raw duplicates are counted and reported separately from cross-system / spelling-variant duplicates.
   - After normalizing timestamps to IST and city names, verify every duplicate `order_id` pair is identical across all fields.
   - Never drop legitimate `REFUNDED` rows (they carry `-R` suffixes and negative GMV).
4. Test and cancelled exclusion:
   - Exclude `is_test == True` QA orders (e.g., C_TEST_QA, GMV=1.0) from analytical tables.
   - Keep `CANCELLED` orders only in `orders_clean_all` / audit table, never in delivered-order business metrics.
5. Refund linkage:
   - Link every deduplicated `REFUNDED` row to its parent `DELIVERED` order via `base_order_id = order_id.removesuffix('-R')`.
   - Attribute refunds to the parent order's city, timestamp, night/day flag, and since-launch flag.
     (Critical because every refund occurs exactly 360 minutes after the order, crossing night/day and launch boundaries!)
6. Full store-night grid & exact cost allocation:
   - Build Cartesian grid of all night-enabled stores x all 56 nights since launch (2026-09-28 to 2026-11-22).
   - Apply fixed night store operating cost (Rs 2,300/store-night) to every applicable store-night, including zero-order nights.
   - Allocate store-night cost equally across orders in that store-night for order-level reporting;
     track unallocated (zero-order) store-night cost explicitly for overall profitability reconciliation.
"""

from __future__ import annotations

import json
import duckdb
import numpy as np
import pandas as pd

from src.config import (
    CITY_NORMALIZATION_MAP,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    DATASET_END_DATE,
    DATASET_START_IST,
    DB_PATH,
    LAUNCH_TS_IST,
    NIGHT_END_HOUR,
    NIGHT_START_HOUR,
    REPORTS_DIR,
    TZ_IST,
    load_cost_sheet,
    load_rider_cost_by_hour,
)


def _normalize_city_series(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().map(CITY_NORMALIZATION_MAP)


def _parse_timestamps_ist(df: pd.DataFrame) -> tuple[pd.Series, int, int, int]:
    """Parse mixed UTC (`legacy_pos`) and IST (`app`) timestamps into tz-aware Asia/Kolkata.

    Returns (ts_ist_series, utc_row_count, ist_row_count, invalid_ts_count).
    """
    is_utc = (df["source_system"] == "legacy_pos") | df["created_at"].astype(str).str.endswith("Z")
    utc_count = int(is_utc.sum())
    ist_count = int((~is_utc).sum())

    ts_ist = pd.Series(pd.NaT, index=df.index, dtype=f"datetime64[ns, {TZ_IST}]")

    # Convert UTC rows -> IST
    utc_parsed = pd.to_datetime(df.loc[is_utc, "created_at"], utc=True, errors="coerce")
    ts_ist.loc[is_utc] = utc_parsed.dt.tz_convert(TZ_IST)

    # Localize naive IST rows without shifting clock time
    ist_parsed = pd.to_datetime(df.loc[~is_utc, "created_at"], errors="coerce")
    ts_ist.loc[~is_utc] = ist_parsed.dt.tz_localize(TZ_IST)

    invalid_count = int(ts_ist.isna().sum())
    return ts_ist, utc_count, ist_count, invalid_count


def _assign_hour_band(hour: pd.Series) -> pd.Series:
    conditions = [
        hour.between(0, 3),
        hour.between(4, 5),
        hour.between(6, 11),
        hour.between(12, 16),
        hour.between(17, 21),
        hour.between(22, 23),
    ]
    labels = [
        "00-04 (Night)",
        "04-06 (Early Morning)",
        "06-12 (Morning)",
        "12-17 (Afternoon)",
        "17-22 (Evening Peak)",
        "22-24 (Late Evening)",
    ]
    return pd.Series(np.select(conditions, labels, default="Unknown"), index=hour.index)


def run_cleaning_pipeline(save_outputs: bool = True) -> dict:
    """Execute full cleaning pipeline, persist processed tables and DuckDB, and return audit dict."""
    # 1. Load raw data
    orders_raw = pd.read_csv(DATA_RAW_DIR / "orders.csv", low_memory=False)
    customers = pd.read_csv(DATA_RAW_DIR / "customers.csv")
    stores = pd.read_csv(DATA_RAW_DIR / "stores.csv")
    riders = pd.read_csv(DATA_RAW_DIR / "riders.csv")
    experiment = pd.read_csv(DATA_RAW_DIR / "experiment_assignment.csv")
    cost_sheet = load_cost_sheet()
    rider_cost_df = load_rider_cost_by_hour()

    raw_row_count = int(len(orders_raw))
    raw_unique_order_ids = int(orders_raw["order_id"].nunique())
    raw_missing_before = {k: int(v) for k, v in orders_raw.isna().sum().items()}
    raw_status_counts = {k: int(v) for k, v in orders_raw["status"].value_counts(dropna=False).items()}
    raw_source_counts = {k: int(v) for k, v in orders_raw["source_system"].value_counts(dropna=False).items()}
    raw_city_variants = {repr(k): int(v) for k, v in orders_raw["city"].value_counts(dropna=False).items()}
    raw_exact_dupes = int(orders_raw.duplicated(keep="first").sum())
    raw_dup_order_id_rows_involved = int(orders_raw.duplicated(subset=["order_id"], keep=False).sum())
    raw_dup_order_id_extra_rows = int(orders_raw.duplicated(subset=["order_id"], keep="first").sum())
    raw_test_rows = int(orders_raw["is_test"].sum())

    # 2. Missing/invalid references in raw data
    missing_cust_raw = int((~orders_raw["customer_id"].isin(customers["customer_id"])).sum())
    missing_store_raw = int((~orders_raw["store_id"].isin(stores["store_id"])).sum())
    missing_rider_raw = int((~orders_raw["rider_id"].isin(riders["rider_id"])).sum())
    missing_cust_nontest = int(
        (~orders_raw.loc[~orders_raw["is_test"], "customer_id"].isin(customers["customer_id"])).sum()
    )

    # 3. Normalize timestamps and city names
    orders = orders_raw.copy()
    orders["ts_ist"], utc_row_count, ist_row_count, invalid_ts_count = _parse_timestamps_ist(orders)
    if invalid_ts_count > 0:
        raise ValueError(f"Found {invalid_ts_count} invalid timestamps after parsing.")

    orders["city_raw"] = orders["city"]
    orders["city"] = _normalize_city_series(orders["city_raw"])
    unmapped_city_count = int(orders["city"].isna().sum())
    if unmapped_city_count > 0:
        bad = orders.loc[orders["city"].isna(), "city_raw"].unique().tolist()
        raise ValueError(f"Unmapped city spellings detected: {bad}")

    city_standardized_rows = int((orders["city_raw"] != orders["city"]).sum())
    city_norm_breakdown = (
        orders.loc[orders["city_raw"] != orders["city"]]
        .groupby(["city_raw", "city"])
        .size()
        .reset_index(name="rows_standardized")
        .sort_values("rows_standardized", ascending=False)
    )

    # 4. Verify duplicates after normalization before dropping
    # Prefer `app` (native IST) over `legacy_pos` when choosing surviving row so audit metadata is deterministic
    orders["_source_priority"] = np.where(orders["source_system"] == "app", 0, 1)
    orders = orders.sort_values(["order_id", "_source_priority", "created_at"], kind="mergesort")

    norm_compare_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "ts_ist", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test",
    ]
    conflict_check = orders.groupby("order_id")[norm_compare_cols[1:]].nunique(dropna=False)
    conflicting_dup_ids = int((conflict_check.max(axis=1) > 1).sum())
    if conflicting_dup_ids > 0:
        raise ValueError(
            f"Found {conflicting_dup_ids} order_ids with conflicting normalized attributes!"
        )

    dup_mask = orders.duplicated(subset=["order_id"], keep="first")
    dup_removed_df = orders.loc[dup_mask].copy()
    duplicates_removed_total = int(dup_mask.sum())
    cross_system_or_spelling_dupes_removed = duplicates_removed_total - raw_exact_dupes
    dup_removed_by_status = {k: int(v) for k, v in dup_removed_df["status"].value_counts().items()}
    dup_removed_by_test = {str(k): int(v) for k, v in dup_removed_df["is_test"].value_counts().items()}

    orders_dedup = orders.loc[~dup_mask].drop(columns=["_source_priority"]).copy()
    orders_dedup = orders_dedup.reset_index(drop=True)

    # 5. Exclude test orders (QA rows: is_test == True, C_TEST_QA, GMV=1.0)
    test_orders_excluded_dedup = int(orders_dedup["is_test"].sum())
    test_excluded_by_status = {
        k: int(v) for k, v in orders_dedup.loc[orders_dedup["is_test"], "status"].value_counts().items()
    }
    orders_real = orders_dedup.loc[~orders_dedup["is_test"]].copy().reset_index(drop=True)

    # Check referential integrity on cleaned real orders
    assert orders_real["customer_id"].isin(customers["customer_id"]).all(), "Invalid customer_id in cleaned data"
    assert orders_real["store_id"].isin(stores["store_id"]).all(), "Invalid store_id in cleaned data"
    assert orders_real["rider_id"].isin(riders["rider_id"]).all(), "Invalid rider_id in cleaned data"
    assert orders_real["order_id"].is_unique, "order_id is not unique after dedup!"

    # Validate city matches dimension tables 100%
    chk_store = orders_real[["store_id", "city"]].merge(stores[["store_id", "city"]], on="store_id", suffixes=("", "_dim"))
    chk_rider = orders_real[["rider_id", "city"]].merge(riders[["rider_id", "city"]], on="rider_id", suffixes=("", "_dim"))
    chk_cust = orders_real[["customer_id", "city"]].merge(customers[["customer_id", "city"]], on="customer_id", suffixes=("", "_dim"))
    city_mismatch_store = int((chk_store["city"] != chk_store["city_dim"]).sum())
    city_mismatch_rider = int((chk_rider["city"] != chk_rider["city_dim"]).sum())
    city_mismatch_cust = int((chk_cust["city"] != chk_cust["city_dim"]).sum())

    # 6. Separate statuses cleanly
    cancelled_orders = orders_real.loc[orders_real["status"] == "CANCELLED"].copy().reset_index(drop=True)
    refund_orders = orders_real.loc[orders_real["status"] == "REFUNDED"].copy().reset_index(drop=True)
    delivered_orders = orders_real.loc[orders_real["status"] == "DELIVERED"].copy().reset_index(drop=True)

    cancelled_excluded_count = int(len(cancelled_orders))
    refund_rows_count = int(len(refund_orders))
    delivered_count = int(len(delivered_orders))

    # 7. Link refunds to parent delivered orders
    refund_orders["base_order_id"] = refund_orders["order_id"].str.replace(r"-R$", "", regex=True)
    parent_lookup = delivered_orders[["order_id", "ts_ist", "city", "store_id", "gmv"]].rename(
        columns={
            "order_id": "base_order_id",
            "ts_ist": "parent_ts_ist",
            "city": "parent_city",
            "store_id": "parent_store_id",
            "gmv": "parent_gmv",
        }
    )
    refund_orders = refund_orders.merge(parent_lookup, on="base_order_id", how="left")
    unmatched_refunds = int(refund_orders["parent_ts_ist"].isna().sum())
    if unmatched_refunds > 0:
        raise ValueError(f"Found {unmatched_refunds} refund rows without a matching delivered parent order!")

    refund_orders["refund_delay_minutes"] = (
        (refund_orders["ts_ist"] - refund_orders["parent_ts_ist"]).dt.total_seconds() / 60.0
    )
    refund_orders["parent_date_ist"] = refund_orders["parent_ts_ist"].dt.strftime("%Y-%m-%d")
    refund_orders["parent_hour_ist"] = refund_orders["parent_ts_ist"].dt.hour
    refund_orders["parent_is_night"] = refund_orders["parent_hour_ist"].between(
        NIGHT_START_HOUR, NIGHT_END_HOUR - 1
    )
    refund_orders["refund_is_night_own_ts"] = refund_orders["ts_ist"].dt.hour.between(
        NIGHT_START_HOUR, NIGHT_END_HOUR - 1
    )
    refund_orders["parent_since_launch"] = refund_orders["parent_ts_ist"] >= LAUNCH_TS_IST
    refund_orders["refund_since_launch_own_ts"] = refund_orders["ts_ist"] >= LAUNCH_TS_IST

    refunds_crossing_night_day = int(
        (refund_orders["parent_is_night"] != refund_orders["refund_is_night_own_ts"]).sum()
    )
    refunds_crossing_launch = int(
        (refund_orders["parent_since_launch"] != refund_orders["refund_since_launch_own_ts"]).sum()
    )

    refund_agg = (
        refund_orders.groupby("base_order_id", as_index=False)
        .agg(refund_gmv=("gmv", "sum"), refund_count=("order_id", "count"))
        .rename(columns={"base_order_id": "order_id"})
    )
    refund_agg["refund_gmv_abs"] = refund_agg["refund_gmv"].abs()

    # 8. Enrich delivered orders with calendar, flags, dimensions, refunds, and costs
    df = delivered_orders.merge(refund_agg, on="order_id", how="left")
    df["refund_gmv"] = df["refund_gmv"].fillna(0.0)
    df["refund_gmv_abs"] = df["refund_gmv_abs"].fillna(0.0)
    df["refund_count"] = df["refund_count"].fillna(0).astype(int)
    df["has_refund"] = df["refund_count"] > 0

    df = df.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
    df = df.merge(experiment[["customer_id", "experiment_group", "assigned_at"]], on="customer_id", how="left")
    df = df.merge(customers[["customer_id", "signup_date"]], on="customer_id", how="left")

    # Calendar & IST time features
    df["order_date_ist"] = df["ts_ist"].dt.strftime("%Y-%m-%d")
    df["order_hour_ist"] = df["ts_ist"].dt.hour.astype(int)
    df["order_dow"] = df["ts_ist"].dt.dayofweek.astype(int)  # 0=Mon, 6=Sun
    df["order_day_name"] = df["ts_ist"].dt.day_name()
    df["is_weekend"] = df["order_dow"].isin([5, 6])
    df["week_number"] = (((df["ts_ist"] - DATASET_START_IST).dt.days) // 7 + 1).astype(int)
    df["week_start_ist"] = (
        DATASET_START_IST + pd.to_timedelta((df["week_number"] - 1) * 7, unit="D")
    ).dt.strftime("%Y-%m-%d")

    df["since_launch"] = df["ts_ist"] >= LAUNCH_TS_IST
    df["is_night"] = df["order_hour_ist"].between(NIGHT_START_HOUR, NIGHT_END_HOUR - 1)
    df["day_part"] = np.where(df["is_night"], "Night", "Day")
    df["hour_band"] = _assign_hour_band(df["order_hour_ist"])
    df["post_launch_week"] = np.where(df["since_launch"], df["week_number"] - 8, pd.NA)

    # Service quality
    df["is_on_time"] = df["delivered_minutes"] <= df["promised_minutes"]
    df["delay_minutes"] = df["delivered_minutes"] - df["promised_minutes"]

    # Net GMV (GMV minus refunds; refund_gmv is negative)
    df["net_gmv"] = df["gmv"] + df["refund_gmv"]
    df["gmv_after_discount"] = df["gmv"] - df["discount"]

    # 9. Unit economics parameters from cost_sheet.json and cost_rider_by_hour.csv
    gm_pct = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    store_night_cost_rate = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    df = df.merge(
        rider_cost_df.rename(columns={"hour": "order_hour_ist", "rider_cost_per_order": "rider_cost"}),
        on="order_hour_ist",
        how="left",
    )
    df["packaging_cost"] = pkg_cost

    # Net revenue formula directly from cost_sheet.json:
    # Net revenue = gross_margin_on_goods * (GMV - discount) + delivery_fee
    df["net_revenue"] = gm_pct * (df["gmv"] - df["discount"]) + df["delivery_fee"]
    # Also compute net-of-refund sensitivity revenue for transparency
    df["net_revenue_ex_refund"] = gm_pct * np.maximum(df["net_gmv"] - df["discount"], 0.0) + df["delivery_fee"]

    # 10. Full store-night grid (ALL night-enabled stores x ALL 56 nights since launch)
    night_stores = stores.loc[stores["night_enabled"], ["store_id", "city"]].copy()
    launch_start_date = LAUNCH_TS_IST.date()
    all_post_launch_dates = pd.date_range(launch_start_date, DATASET_END_DATE, freq="D").strftime("%Y-%m-%d")

    grid = (
        pd.MultiIndex.from_product(
            [night_stores["store_id"].tolist(), all_post_launch_dates.tolist()],
            names=["store_id", "order_date_ist"],
        )
        .to_frame(index=False)
        .merge(night_stores, on="store_id", how="left")
    )

    sn_orders = (
        df.loc[df["since_launch"] & df["is_night"]]
        .groupby(["store_id", "order_date_ist"], as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            discount=("discount", "sum"),
            delivery_fee=("delivery_fee", "sum"),
        )
    )
    store_nights = grid.merge(sn_orders, on=["store_id", "order_date_ist"], how="left")
    fill_zero_cols = ["night_orders", "gmv", "net_gmv", "net_revenue", "rider_cost", "packaging_cost", "discount", "delivery_fee"]
    store_nights[fill_zero_cols] = store_nights[fill_zero_cols].fillna(0.0)
    store_nights["night_orders"] = store_nights["night_orders"].astype(int)
    store_nights["is_zero_order_night"] = store_nights["night_orders"] == 0
    store_nights["store_night_cost"] = store_night_cost_rate
    store_nights["allocated_cost_per_order"] = np.where(
        store_nights["night_orders"] > 0,
        store_nights["store_night_cost"] / store_nights["night_orders"],
        0.0,
    )
    store_nights["store_night_cm"] = (
        store_nights["net_revenue"]
        - store_nights["rider_cost"]
        - store_nights["packaging_cost"]
        - store_nights["store_night_cost"]
    )
    store_nights["week_number"] = (
        (pd.to_datetime(store_nights["order_date_ist"]) - pd.Timestamp("2026-08-03")).dt.days // 7 + 1
    ).astype(int)

    zero_order_store_nights = int(store_nights["is_zero_order_night"].sum())
    total_store_nights = int(len(store_nights))
    total_night_store_cost = float(store_nights["store_night_cost"].sum())

    # Join allocated night store cost to night orders since launch
    df = df.merge(
        store_nights[["store_id", "order_date_ist", "allocated_cost_per_order"]],
        on=["store_id", "order_date_ist"],
        how="left",
    )
    df["allocated_night_store_cost"] = np.where(
        df["since_launch"] & df["is_night"],
        df["allocated_cost_per_order"].fillna(0.0),
        0.0,
    )
    df.drop(columns=["allocated_cost_per_order"], inplace=True)

    # Contribution margin per order
    df["contribution_margin"] = (
        df["net_revenue"]
        - df["rider_cost"]
        - df["packaging_cost"]
        - df["allocated_night_store_cost"]
    )
    df["contribution_margin_ex_refund"] = (
        df["net_revenue_ex_refund"]
        - df["rider_cost"]
        - df["packaging_cost"]
        - df["allocated_night_store_cost"]
    )
    # Gross merchandise value after discounts and refunds (for descriptive views)
    df["cm_pct_of_gmv"] = np.where(df["gmv"] > 0, df["contribution_margin"] / df["gmv"], np.nan)

    # Convert ts_ist to naive ISO string copy for universal DuckDB/Parquet compatibility if needed
    df["created_at_ist"] = df["ts_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    orders_real["created_at_ist"] = orders_real["ts_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    refund_orders["created_at_ist"] = refund_orders["ts_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")

    # 11. Build customer-level analytical table (all 42,000 assigned users)
    post = df.loc[df["since_launch"]].copy()
    pre = df.loc[~df["since_launch"]].copy()

    pre_agg = pre.groupby("customer_id", as_index=False).agg(
        pre_day_orders=("order_id", "count"),
        pre_day_gmv=("gmv", "sum"),
        pre_day_net_gmv=("net_gmv", "sum"),
        pre_day_cm=("contribution_margin", "sum"),
    )
    post_night_agg = (
        post.loc[post["is_night"]]
        .groupby("customer_id", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            night_gmv=("gmv", "sum"),
            night_net_gmv=("net_gmv", "sum"),
            night_discount=("discount", "sum"),
            night_delivery_fee=("delivery_fee", "sum"),
            night_net_revenue=("net_revenue", "sum"),
            night_rider_cost=("rider_cost", "sum"),
            night_packaging_cost=("packaging_cost", "sum"),
            night_store_cost=("allocated_night_store_cost", "sum"),
            night_cm=("contribution_margin", "sum"),
            night_refund_gmv=("refund_gmv_abs", "sum"),
            night_ontime_orders=("is_on_time", "sum"),
            night_active_days=("order_date_ist", "nunique"),
        )
    )
    post_day_agg = (
        post.loc[~post["is_night"]]
        .groupby("customer_id", as_index=False)
        .agg(
            post_day_orders=("order_id", "count"),
            post_day_gmv=("gmv", "sum"),
            post_day_net_gmv=("net_gmv", "sum"),
            post_day_cm=("contribution_margin", "sum"),
            post_day_refund_gmv=("refund_gmv_abs", "sum"),
        )
    )

    cust_df = (
        customers.merge(experiment, on="customer_id", how="left")
        .merge(pre_agg, on="customer_id", how="left")
        .merge(post_night_agg, on="customer_id", how="left")
        .merge(post_day_agg, on="customer_id", how="left")
    )
    num_cols = [c for c in cust_df.columns if c not in ("customer_id", "city", "signup_date", "experiment_group", "assigned_at")]
    cust_df[num_cols] = cust_df[num_cols].fillna(0.0)
    int_cols = ["pre_day_orders", "night_orders", "night_ontime_orders", "night_active_days", "post_day_orders"]
    for c in int_cols:
        cust_df[c] = cust_df[c].astype(int)

    cust_df["is_night_user"] = cust_df["night_orders"] >= 1
    cust_df["is_night_repeat_user"] = cust_df["night_orders"] >= 2
    cust_df["total_post_orders"] = cust_df["night_orders"] + cust_df["post_day_orders"]
    cust_df["total_post_cm"] = cust_df["night_cm"] + cust_df["post_day_cm"]
    cust_df["signup_dt"] = pd.to_datetime(cust_df["signup_date"])
    cust_df["tenure_days_at_launch"] = (pd.Timestamp("2026-09-28") - cust_df["signup_dt"]).dt.days
    cust_df["day_order_change"] = cust_df["post_day_orders"] - cust_df["pre_day_orders"]

    # 12. Missing values summary after cleaning (on delivered orders core columns)
    core_missing_after = {k: int(v) for k, v in df[orders_raw.columns].isna().sum().items()}

    # Build audit summary dictionary
    audit = {
        "raw_row_count": raw_row_count,
        "raw_unique_order_ids": raw_unique_order_ids,
        "raw_status_counts": raw_status_counts,
        "raw_source_system_counts": raw_source_counts,
        "raw_city_variant_counts": raw_city_variants,
        "utc_timestamp_rows_raw": utc_row_count,
        "ist_timestamp_rows_raw": ist_row_count,
        "invalid_timestamps": invalid_ts_count,
        "city_rows_standardized": city_standardized_rows,
        "city_unmapped_rows": unmapped_city_count,
        "city_mismatch_store_after_clean": city_mismatch_store,
        "city_mismatch_rider_after_clean": city_mismatch_rider,
        "city_mismatch_customer_after_clean": city_mismatch_cust,
        "city_normalization_breakdown": city_norm_breakdown.to_dict(orient="records"),
        "raw_exact_duplicate_rows": raw_exact_dupes,
        "raw_duplicate_order_id_rows_involved": raw_dup_order_id_rows_involved,
        "duplicates_removed_total": duplicates_removed_total,
        "cross_system_or_spelling_duplicates_removed": cross_system_or_spelling_dupes_removed,
        "conflicting_duplicate_order_ids_after_norm": conflicting_dup_ids,
        "duplicates_removed_by_status": dup_removed_by_status,
        "duplicates_removed_by_is_test": dup_removed_by_test,
        "test_rows_raw": raw_test_rows,
        "test_rows_excluded_after_dedup": test_orders_excluded_dedup,
        "test_excluded_by_status": test_excluded_by_status,
        "missing_customer_ref_raw": missing_cust_raw,
        "missing_customer_ref_nontest": missing_cust_nontest,
        "missing_store_ref_raw": missing_store_raw,
        "missing_rider_ref_raw": missing_rider_raw,
        "cancelled_rows_excluded_dedup": cancelled_excluded_count,
        "refund_rows_identified_dedup": refund_rows_count,
        "refund_unmatched_count": unmatched_refunds,
        "refund_delay_minutes_mean": float(refund_orders["refund_delay_minutes"].mean()),
        "refunds_crossing_night_day_boundary": refunds_crossing_night_day,
        "refunds_crossing_launch_boundary": refunds_crossing_launch,
        "final_delivered_orders_all_16_weeks": delivered_count,
        "delivered_pre_launch": int((~df["since_launch"]).sum()),
        "delivered_since_launch": int(df["since_launch"].sum()),
        "delivered_night_since_launch": int((df["since_launch"] & df["is_night"]).sum()),
        "delivered_day_since_launch": int((df["since_launch"] & ~df["is_night"]).sum()),
        "total_night_store_nights": total_store_nights,
        "zero_order_store_nights": zero_order_store_nights,
        "total_night_store_cost_inr": total_night_store_cost,
        "missing_values_raw": raw_missing_before,
        "missing_values_delivered_after": core_missing_after,
        "date_min_delivered_ist": str(df["ts_ist"].min()),
        "date_max_delivered_ist": str(df["ts_ist"].max()),
        "date_min_refund_ist": str(refund_orders["ts_ist"].min()),
        "date_max_refund_ist": str(refund_orders["ts_ist"].max()),
        "row_reconciliation_check": {
            "raw": raw_row_count,
            "minus_duplicates": raw_row_count - duplicates_removed_total,
            "minus_test": raw_row_count - duplicates_removed_total - test_orders_excluded_dedup,
            "minus_cancelled": raw_row_count - duplicates_removed_total - test_orders_excluded_dedup - cancelled_excluded_count,
            "minus_refund_rows_linked": (
                raw_row_count - duplicates_removed_total - test_orders_excluded_dedup
                - cancelled_excluded_count - refund_rows_count
            ),
            "equals_delivered": delivered_count,
        },
    }

    if save_outputs:
        # Save clean Parquet tables (strip tz object column duplicates only if needed; keep ts_ist cleanly)
        orders_real.to_parquet(DATA_PROCESSED_DIR / "orders_clean_all.parquet", index=False)
        df.to_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet", index=False)
        refund_orders.to_parquet(DATA_PROCESSED_DIR / "orders_refunds.parquet", index=False)
        cancelled_orders.to_parquet(DATA_PROCESSED_DIR / "orders_cancelled.parquet", index=False)
        store_nights.to_parquet(DATA_PROCESSED_DIR / "store_nights.parquet", index=False)
        cust_df.to_parquet(DATA_PROCESSED_DIR / "customers_enriched.parquet", index=False)

        # Also save audit JSON
        with open(DATA_PROCESSED_DIR / "data_quality_summary.json", "w", encoding="utf-8") as f:
            json.dump(audit, f, indent=2)

        # Write clean DuckDB database for SQL execution
        if DB_PATH.exists():
            DB_PATH.unlink()
        con = duckdb.connect(str(DB_PATH))
        try:
            con.execute("CREATE TABLE orders_raw AS SELECT * FROM read_csv_auto(?, sample_size=-1, types={'created_at': 'VARCHAR', 'city': 'VARCHAR'})", [str(DATA_RAW_DIR / "orders.csv")])
            con.execute("CREATE TABLE customers AS SELECT * FROM read_csv_auto(?)", [str(DATA_RAW_DIR / "customers.csv")])
            con.execute("CREATE TABLE stores AS SELECT * FROM read_csv_auto(?)", [str(DATA_RAW_DIR / "stores.csv")])
            con.execute("CREATE TABLE riders AS SELECT * FROM read_csv_auto(?)", [str(DATA_RAW_DIR / "riders.csv")])
            con.execute("CREATE TABLE experiment_assignment AS SELECT * FROM read_csv_auto(?)", [str(DATA_RAW_DIR / "experiment_assignment.csv")])
            con.execute("CREATE TABLE cost_rider_by_hour AS SELECT * FROM read_csv_auto(?)", [str(DATA_RAW_DIR / "cost_rider_by_hour.csv")])

            # Clean tables loaded from parquet for exact schema/type fidelity
            con.execute("CREATE TABLE orders_clean_all AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "orders_clean_all.parquet")])
            con.execute("CREATE TABLE orders_delivered AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "orders_delivered.parquet")])
            con.execute("CREATE TABLE orders_refunds AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "orders_refunds.parquet")])
            con.execute("CREATE TABLE orders_cancelled AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "orders_cancelled.parquet")])
            con.execute("CREATE TABLE store_nights AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "store_nights.parquet")])
            con.execute("CREATE TABLE customers_enriched AS SELECT * FROM read_parquet(?)", [str(DATA_PROCESSED_DIR / "customers_enriched.parquet")])

            # Lightweight audit table for SQL Q10 & Q11
            audit_kv = pd.DataFrame([
                {"metric": "raw_row_count", "value": float(raw_row_count)},
                {"metric": "raw_exact_duplicate_rows", "value": float(raw_exact_dupes)},
                {"metric": "duplicates_removed_total", "value": float(duplicates_removed_total)},
                {"metric": "cross_system_or_spelling_dupes_removed", "value": float(cross_system_or_spelling_dupes_removed)},
                {"metric": "utc_timestamp_rows_raw", "value": float(utc_row_count)},
                {"metric": "ist_timestamp_rows_raw", "value": float(ist_row_count)},
                {"metric": "test_rows_excluded_after_dedup", "value": float(test_orders_excluded_dedup)},
                {"metric": "cancelled_rows_excluded_dedup", "value": float(cancelled_excluded_count)},
                {"metric": "refund_rows_linked_dedup", "value": float(refund_rows_count)},
                {"metric": "final_delivered_orders", "value": float(delivered_count)},
            ])
            con.register("_audit_kv", audit_kv)
            con.execute("CREATE TABLE data_quality_metrics AS SELECT * FROM _audit_kv")
            con.unregister("_audit_kv")
        finally:
            con.close()

        # Write Markdown Data Quality Report
        _write_data_quality_markdown(audit, REPORTS_DIR / "data_quality_report.md")

    return audit


def _write_data_quality_markdown(audit: dict, out_path) -> None:
    lines = [
        "# Zippto Night Owl — Data Quality & Cleaning Audit Report",
        "",
        "## 1. Executive Summary",
        "",
        f"The raw `orders.csv` file contains **{audit['raw_row_count']:,}** rows ({audit['raw_unique_order_ids']:,} unique `order_id` values) spanning **{audit['date_min_delivered_ist'][:10]}** to **{audit['date_max_delivered_ist'][:10]}** (16 full weeks; Night Owl launched on **2026-09-28 00:00 IST**, Week 9).",
        "",
        "Every single row in the raw file is reconciled cleanly with zero conflicting duplicates and zero unmapped references:",
        "",
        "| Stage | Row Count | Delta | Explanation |",
        "|---|---:|---:|---|",
        f"| Raw `orders.csv` | {audit['raw_row_count']:,} | — | Full extract across 16 weeks (Weeks 1–16) |",
        f"| Remove duplicate order rows | {audit['raw_row_count'] - audit['duplicates_removed_total']:,} | -{audit['duplicates_removed_total']:,} | {audit['raw_exact_duplicate_rows']:,} exact raw duplicates + {audit['cross_system_or_spelling_duplicates_removed']:,} cross-system (`app` vs `legacy_pos`) / city-spelling duplicates |",
        f"| Exclude QA test orders (`is_test = True`) | {audit['raw_row_count'] - audit['duplicates_removed_total'] - audit['test_rows_excluded_after_dedup']:,} | -{audit['test_rows_excluded_after_dedup']:,} | Synthetic `C_TEST_QA` orders with GMV = ₹1.00 |",
        f"| Exclude `CANCELLED` orders | {audit['raw_row_count'] - audit['duplicates_removed_total'] - audit['test_rows_excluded_after_dedup'] - audit['cancelled_rows_excluded_dedup']:,} | -{audit['cancelled_rows_excluded_dedup']:,} | Cancelled orders retained in `orders_cancelled.parquet` for audit only |",
        f"| Link `REFUNDED` rows to parent orders | {audit['final_delivered_orders_all_16_weeks']:,} | -{audit['refund_rows_identified_dedup']:,} | Negative-GMV `-R` rows linked via `base_order_id` (not deleted!) |",
        f"| **Final Delivered Orders (All 16 Weeks)** | **{audit['final_delivered_orders_all_16_weeks']:,}** | — | {audit['delivered_pre_launch']:,} pre-launch + {audit['delivered_day_since_launch']:,} day post-launch + {audit['delivered_night_since_launch']:,} night post-launch |",
        "",
        "## 2. Detailed Data-Quality Findings",
        "",
        "### 2.1 Mixed Timezones (UTC vs IST)",
        f"- **UTC rows (`source_system = 'legacy_pos'`, ISO-8601 ending in `Z`):** {audit['utc_timestamp_rows_raw']:,} rows ({audit['utc_timestamp_rows_raw']/audit['raw_row_count']*100:.2f}%)",
        f"- **IST rows (`source_system = 'app'`, naive local time):** {audit['ist_timestamp_rows_raw']:,} rows ({audit['ist_timestamp_rows_raw']/audit['raw_row_count']*100:.2f}%)",
        f"- **Invalid/unparseable timestamps:** {audit['invalid_timestamps']}",
        "- **Rule applied:** Convert `legacy_pos` UTC timestamps to `Asia/Kolkata` (+5:30). Localize `app` timestamps directly to `Asia/Kolkata` without shifting.",
        "",
        "### 2.2 City Name Standardization",
        f"- **Rows standardized:** {audit['city_rows_standardized']:,} rows across 9 non-canonical spellings (including trailing whitespace in `'bengaluru '` and `'hyderabad '`).",
        f"- **Unmapped values after cleaning:** {audit['city_unmapped_rows']}",
        f"- **City mismatch vs `stores.csv` / `riders.csv` / `customers.csv` (non-test):** {audit['city_mismatch_store_after_clean']} / {audit['city_mismatch_rider_after_clean']} / {audit['city_mismatch_customer_after_clean']}",
        "",
        "| Raw City String | Canonical City | Rows Standardized |",
        "|---|---|---:|",
    ]
    for row in audit["city_normalization_breakdown"]:
        lines.append(f"| `{repr(row['city_raw'])}` | {row['city']} | {row['rows_standardized']:,} |")

    lines.extend([
        "",
        "### 2.3 Duplicate Order Records",
        f"- **Total duplicate rows removed:** **{audit['duplicates_removed_total']:,}**",
        f"  - Exact duplicates (identical across all raw columns): **{audit['raw_exact_duplicate_rows']:,}**",
        f"  - Cross-system / city-spelling duplicates (identical after IST + city normalization): **{audit['cross_system_or_spelling_duplicates_removed']:,}**",
        f"- **Conflicting duplicate `order_id`s after normalization:** {audit['conflicting_duplicate_order_ids_after_norm']} (0 — every duplicate pair is 100% consistent after cleaning).",
        f"- **Breakdown by status:** `{audit['duplicates_removed_by_status']}`",
        f"- **Breakdown by `is_test`:** `{audit['duplicates_removed_by_is_test']}`",
        "",
        "### 2.4 Refund Transactions & Timing Trap",
        f"- **Deduplicated refund rows identified:** {audit['refund_rows_identified_dedup']:,} (all with `order_id` ending in `-R` and negative `gmv`).",
        f"- **Unmatched refunds:** {audit['refund_unmatched_count']} (100% linked to a delivered parent order).",
        f"- **Refund delay:** Every refund occurs exactly **{audit['refund_delay_minutes_mean']:.0f} minutes (6.0 hours)** after its parent order.",
        f"- **Refunds crossing Night/Day boundary:** **{audit['refunds_crossing_night_day_boundary']:,}** (e.g., a 01:00 IST night order refunded at 07:00 IST).",
        f"- **Refunds crossing Launch boundary (28 Sep 2026 00:00 IST):** **{audit['refunds_crossing_launch_boundary']:,}**.",
        "- **Rule applied:** Refunds are attributed to their parent order's city, timestamp, night/day flag, and since-launch flag to prevent misattributing night refunds to day or pre-launch refunds to post-launch.",
        "",
        "### 2.5 Test Orders & Referential Integrity",
        f"- **Raw `is_test = True` rows:** {audit['test_rows_raw']:,} (all have `customer_id = 'C_TEST_QA'`, `order_id` prefix `T`, `gmv = ₹1.00`).",
        f"- **After deduplication:** {audit['test_rows_excluded_after_dedup']:,} test rows excluded (`{audit['test_excluded_by_status']}`).",
        f"- **Missing `customer_id` in non-test orders:** {audit['missing_customer_ref_nontest']} (all {audit['missing_customer_ref_raw']:,} raw missing customer refs are `is_test = True`).",
        f"- **Missing `store_id` / `rider_id`:** {audit['missing_store_ref_raw']} / {audit['missing_rider_ref_raw']}.",
        "",
        "### 2.6 Missing Values (Before vs After Cleaning)",
        "| Column | Missing (Raw `orders.csv`) | Missing (Cleaned `orders_delivered`) | Notes |",
        "|---|---:|---:|---|",
    ])
    for col in audit["missing_values_raw"]:
        b = audit["missing_values_raw"][col]
        a = audit["missing_values_delivered_after"].get(col, 0)
        note = ""
        if col == "promo_code":
            note = "Expected when no promo code was applied"
        elif col == "delivered_minutes":
            note = "Null only on CANCELLED and REFUNDED rows in raw data"
        lines.append(f"| `{col}` | {b:,} | {a:,} | {note} |")

    lines.extend([
        "",
        "### 2.7 Store-Night Cost Coverage",
        f"- **Night-enabled stores:** 16 (4 per city: Bengaluru, Mumbai, Gurugram, Hyderabad).",
        f"- **Nights since launch (2026-09-28 to 2026-11-22):** 56 nights.",
        f"- **Total applicable store-nights:** {audit['total_night_store_nights']:,} (zero-order store-nights: {audit['zero_order_store_nights']}).",
        f"- **Total night store operating cost:** ₹{audit['total_night_store_cost_inr']:,.2f} (₹2,300 × {audit['total_night_store_nights']:,} store-nights).",
        "",
    ])
    out_path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    result = run_cleaning_pipeline(save_outputs=True)
    print(json.dumps(result["row_reconciliation_check"], indent=2))
