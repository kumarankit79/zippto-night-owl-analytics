"""Generate clean, portfolio-ready Jupyter notebooks in notebooks/."""

from __future__ import annotations

import sys
from pathlib import Path
import nbformat as nbf

ROOT_DIR = Path(__file__).resolve().parent.parent
NB_DIR = ROOT_DIR / "notebooks"
NB_DIR.mkdir(parents=True, exist_ok=True)


def build_nb1() -> Path:
    nb = nbf.v4.new_notebook()
    nb.cells = [
        nbf.v4.new_markdown_cell(
            "# 01 — Zippto Night Owl: Data Quality, Cleaning & Unit Economics\n\n"
            "This notebook walks through raw data profiling, timezone/city/duplicate/refund cleaning, "
            "all 12 DuckDB SQL business questions, and unit economics analysis."
        ),
        nbf.v4.new_code_cell(
            "import sys, json\n"
            "from pathlib import Path\n"
            "import duckdb, pandas as pd\n\n"
            "ROOT = Path('..').resolve()\n"
            "sys.path.insert(0, str(ROOT))\n"
            "from src.config import DATA_PROCESSED_DIR, DB_PATH, OUTPUTS_DIR\n"
            "from src.data_cleaning import run_cleaning_pipeline\n\n"
            "audit = json.loads((DATA_PROCESSED_DIR / 'data_quality_summary.json').read_text())\n"
            "pd.DataFrame([audit['row_reconciliation_check']])"
        ),
        nbf.v4.new_markdown_cell("## 1. Load Processed Tables & Audit Summary"),
        nbf.v4.new_code_cell(
            "delivered = pd.read_parquet(DATA_PROCESSED_DIR / 'orders_delivered.parquet')\n"
            "store_nights = pd.read_parquet(DATA_PROCESSED_DIR / 'store_nights.parquet')\n"
            "print('Delivered shape:', delivered.shape)\n"
            "print('Store-nights shape:', store_nights.shape)\n"
            "print('Zero-order store-nights:', int(store_nights['is_zero_order_night'].sum()))\n"
            "delivered[['order_id','city','created_at_ist','day_part','gmv','refund_gmv','net_gmv','net_revenue','rider_cost','packaging_cost','allocated_night_store_cost','contribution_margin']].head(5)"
        ),
        nbf.v4.new_markdown_cell("## 2. All 12 Business Questions (DuckDB SQL)"),
        nbf.v4.new_code_cell(
            "answers = pd.read_csv(OUTPUTS_DIR / 'answers_12_questions.csv')\n"
            "pd.set_option('display.max_colwidth', None)\n"
            "answers[['question_id', 'question', 'answer_summary']]"
        ),
        nbf.v4.new_markdown_cell("## 3. Unit Economics Summary (Night vs Day & City-Wise Night CM)"),
        nbf.v4.new_code_cell(
            "pd.read_csv(OUTPUTS_DIR / 'unit_economics_summary.csv')[['day_part','orders','aov_gmv','net_rev_per_order','rider_per_order','pkg_per_order','store_per_order','cm_per_order','contribution_margin']]"
        ),
        nbf.v4.new_code_cell(
            "pd.read_csv(OUTPUTS_DIR / 'unit_economics_night_by_city.csv')[['city','night_orders','orders_per_store_night','aov_gmv','var_cm_per_order','cm_per_order','contribution_margin','breakeven_orders_per_sn']]"
        ),
    ]
    out = NB_DIR / "01_eda_and_cleaning.ipynb"
    nbf.write(nb, out)
    return out


def build_nb2() -> Path:
    nb = nbf.v4.new_notebook()
    nb.cells = [
        nbf.v4.new_markdown_cell(
            "# 02 — Zippto Night Owl: A/B Experiment Analysis & 28-Day Demand Forecast\n\n"
            "Customer-level causal inference for the free-delivery experiment (42,000 randomized users), "
            "week-by-week novelty check, and chronologically validated 28-day night demand forecast."
        ),
        nbf.v4.new_code_cell(
            "import json\n"
            "from pathlib import Path\n"
            "import pandas as pd\n\n"
            "ROOT = Path('..').resolve()\n"
            "OUT = ROOT / 'outputs'\n"
            "exp = json.loads((OUT / 'experiment_results.json').read_text())\n"
            "fc = json.loads((OUT / 'forecast_metrics.json').read_text())\n"
            "print('SRM p-value:', round(exp['randomization']['srm_p_value'], 4))\n"
            "print('Orders/user lift (%):', round(exp['night_orders_per_user']['relative_lift_pct'], 2), 'p =', exp['night_orders_per_user']['p_value'])\n"
            "print('Novelty:', exp['novelty_effect']['interpretation'])"
        ),
        nbf.v4.new_markdown_cell("## 1. Weekly Novelty Effect Table"),
        nbf.v4.new_code_cell(
            "pd.read_csv(OUT / 'experiment_weekly_novelty.csv')"
        ),
        nbf.v4.new_markdown_cell("## 2. Heterogeneous Treatment Effects by City"),
        nbf.v4.new_code_cell(
            "pd.read_csv(OUT / 'experiment_city_hte.csv')"
        ),
        nbf.v4.new_markdown_cell("## 3. Demand Forecast Holdout Evaluation & Next 28 Days"),
        nbf.v4.new_code_cell(
            "print('Best model:', fc['best_model'])\n"
            "pd.read_csv(OUT / 'forecast_model_comparison.csv')"
        ),
        nbf.v4.new_code_cell(
            "pd.read_csv(OUT / 'forecast_next_28_days.csv').head(14)"
        ),
    ]
    out = NB_DIR / "02_experiment_and_forecasting.ipynb"
    nbf.write(nb, out)
    return out


if __name__ == "__main__":
    p1 = build_nb1()
    p2 = build_nb2()
    print("Built notebooks:", p1, p2)
