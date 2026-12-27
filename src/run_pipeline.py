"""End-to-end orchestrator for Zippto Night Owl Analytics."""

from __future__ import annotations

import time
from src.data_cleaning import run_cleaning_pipeline
from src.analytics import (
    compute_customer_and_trend_analysis,
    compute_unit_economics_tables,
    run_all_12_questions,
)
from src.experiment import run_experiment_analysis
from src.forecasting import run_demand_forecast


def main() -> None:
    t0 = time.time()
    print("[1/5] Running data quality audit & cleaning pipeline...")
    audit = run_cleaning_pipeline(save_outputs=True)
    print(f"      -> Delivered orders: {audit['final_delivered_orders_all_16_weeks']:,}")
    print(f"      -> Duplicates removed: {audit['duplicates_removed_total']:,}")
    print(f"      -> UTC rows raw: {audit['utc_timestamp_rows_raw']:,}")

    print("[2/5] Executing all 12 DuckDB SQL business questions...")
    run_all_12_questions()

    print("[3/5] Computing unit economics & customer/trend tables...")
    econ = compute_unit_economics_tables()
    compute_customer_and_trend_analysis()
    night_row = econ["overall_day_night"].loc[econ["overall_day_night"]["day_part"] == "Night"].iloc[0]
    day_row = econ["overall_day_night"].loc[econ["overall_day_night"]["day_part"] == "Day"].iloc[0]
    print(f"      -> Night CM/order: ₹{night_row['cm_per_order']:,.2f} | Total: ₹{night_row['contribution_margin']:,.2f}")
    print(f"      -> Day   CM/order: ₹{day_row['cm_per_order']:,.2f} | Total: ₹{day_row['contribution_margin']:,.2f}")

    print("[4/5] Running A/B experiment evaluation & novelty-effect tests...")
    exp = run_experiment_analysis(save_outputs=True)
    print(f"      -> Orders/user lift: +{exp['night_orders_per_user']['relative_lift_pct']:.2f}% (p={exp['night_orders_per_user']['p_value']:.2e})")
    print(f"      -> Novelty: {exp['novelty_effect']['interpretation']}")

    print("[5/5] Running 4-week night demand forecasting...")
    fc = run_demand_forecast(save_outputs=True)
    print(f"      -> Best model: {fc['best_model']} (RMSE={fc['best_model_metrics']['rmse']:.2f})")
    print(f"      -> Next 28d total forecast: {fc['predicted_total_28d_orders']:,.0f} orders")

    print(f"\nDone in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
