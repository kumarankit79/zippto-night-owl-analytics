"""Automated validation test suite for Zippto Night Owl Analytics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import DATA_PROCESSED_DIR, DB_PATH, LAUNCH_TS_IST, OUTPUTS_DIR, load_cost_sheet


@pytest.fixture(scope="module")
def delivered():
    return pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")


@pytest.fixture(scope="module")
def store_nights():
    return pd.read_parquet(DATA_PROCESSED_DIR / "store_nights.parquet")


@pytest.fixture(scope="module")
def customers():
    return pd.read_parquet(DATA_PROCESSED_DIR / "customers_enriched.parquet")


@pytest.fixture(scope="module")
def audit():
    return json.loads((DATA_PROCESSED_DIR / "data_quality_summary.json").read_text(encoding="utf-8"))


def test_row_reconciliation(audit, delivered):
    rec = audit["row_reconciliation_check"]
    assert rec["minus_duplicates"] == audit["raw_row_count"] - audit["duplicates_removed_total"]
    assert rec["minus_test"] == rec["minus_duplicates"] - audit["test_rows_excluded_after_dedup"]
    assert rec["minus_cancelled"] == rec["minus_test"] - audit["cancelled_rows_excluded_dedup"]
    assert rec["minus_refund_rows_linked"] == rec["minus_cancelled"] - audit["refund_rows_identified_dedup"]
    assert rec["equals_delivered"] == len(delivered)


def test_unique_order_ids_and_no_test_or_cancelled(delivered):
    assert delivered["order_id"].is_unique, "Duplicate order_ids found in cleaned delivered table!"
    assert (~delivered["is_test"]).all(), "Test orders leaked into delivered table!"
    assert (delivered["status"] == "DELIVERED").all(), "Non-delivered statuses leaked!"
    assert delivered["delivered_minutes"].notna().all(), "Null delivered_minutes in delivered table!"


def test_city_normalization_integrity(delivered, audit):
    assert set(delivered["city"].unique()) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    assert audit["city_unmapped_rows"] == 0
    assert audit["city_mismatch_store_after_clean"] == 0
    assert audit["city_mismatch_rider_after_clean"] == 0
    assert audit["city_mismatch_customer_after_clean"] == 0


def test_timezone_and_night_day_classification(delivered):
    assert str(delivered["ts_ist"].dt.tz) == "Asia/Kolkata"
    assert ((delivered["order_hour_ist"] >= 0) & (delivered["order_hour_ist"] <= 23)).all()
    expected_night = delivered["order_hour_ist"].isin([0, 1, 2, 3])
    assert (delivered["is_night"] == expected_night).all()
    # Zero night orders before launch
    assert (delivered.loc[~delivered["since_launch"], "is_night"] == False).all()
    # All night orders on night-enabled stores
    assert (delivered.loc[delivered["is_night"], "night_enabled"] == True).all()


def test_refund_linkage_and_net_gmv(delivered, audit):
    assert audit["refund_unmatched_count"] == 0
    assert (delivered["refund_gmv"] <= 0.0).all()
    assert (delivered["refund_gmv_abs"] <= delivered["gmv"] + 1e-6).all()
    assert np.allclose(delivered["net_gmv"], delivered["gmv"] + delivered["refund_gmv"], atol=1e-6)
    refunds = pd.read_parquet(DATA_PROCESSED_DIR / "orders_refunds.parquet")
    assert np.isclose(refunds["gmv"].abs().sum(), delivered["refund_gmv_abs"].sum(), atol=1e-4)


def test_unit_economics_and_store_night_cost_exact(delivered, store_nights):
    cost_sheet = load_cost_sheet()
    gm_pct = cost_sheet["gross_margin_on_goods"]
    pkg = cost_sheet["packaging_cost_per_order"]
    sn_rate = cost_sheet["night_store_cost_per_store_per_night_inr"]

    # Store-night grid must cover ALL 16 night-enabled stores x 56 nights = 896
    assert len(store_nights) == 16 * 56
    assert np.isclose(store_nights["store_night_cost"].sum(), 896 * sn_rate)

    # Exact formula checks
    expected_rev = gm_pct * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    assert np.allclose(delivered["net_revenue"], expected_rev, atol=1e-6)
    assert np.allclose(delivered["packaging_cost"], pkg, atol=1e-6)

    # Reconcile allocated store-night cost vs total store-night fixed cost
    night_post = delivered.loc[delivered["since_launch"] & delivered["is_night"]]
    active_sn_cost = store_nights.loc[~store_nights["is_zero_order_night"], "store_night_cost"].sum()
    assert np.isclose(night_post["allocated_night_store_cost"].sum(), active_sn_cost, atol=1e-2)

    # Order-level CM formula
    expected_cm = (
        delivered["net_revenue"]
        - delivered["rider_cost"]
        - delivered["packaging_cost"]
        - delivered["allocated_night_store_cost"]
    )
    assert np.allclose(delivered["contribution_margin"], expected_cm, atol=1e-6)


def test_experiment_integrity(customers, delivered):
    assert len(customers) == 42000
    assert customers["customer_id"].is_unique
    assert set(customers["experiment_group"].unique()) == {"free_delivery", "control"}
    # Exact fee compliance on night orders
    night = delivered.loc[delivered["since_launch"] & delivered["is_night"]]
    assert (night.loc[night["experiment_group"] == "free_delivery", "delivery_fee"] == 0.0).all()
    assert (night.loc[night["experiment_group"] == "control", "delivery_fee"] == 25.0).all()
    # Reconcile night order counts
    assert customers["night_orders"].sum() == len(night)


def test_duckdb_tables_and_outputs_exist():
    assert DB_PATH.exists()
    con = duckdb.connect(str(DB_PATH), read_only=True)
    tables = set(con.execute("SHOW TABLES").df()["name"].tolist())
    con.close()
    for required in ("orders_raw", "orders_delivered", "orders_refunds", "store_nights", "customers_enriched", "data_quality_metrics"):
        assert required in tables

    for fn in ("answers_12_questions.csv", "unit_economics_summary.csv", "experiment_results.json", "forecast_metrics.json", "forecast_next_28_days.csv"):
        assert (OUTPUTS_DIR / fn).exists(), f"Missing output file: {fn}"


def test_forecast_no_nans_and_length():
    fc = pd.read_csv(OUTPUTS_DIR / "forecast_next_28_days.csv")
    assert len(fc) == 28
    assert fc["predicted_night_orders"].notna().all()
    assert (fc["predicted_night_orders"] >= 0).all()
    assert (fc["upper_95"] >= fc["predicted_night_orders"]).all()
    assert (fc["predicted_night_orders"] >= fc["lower_95"]).all()
