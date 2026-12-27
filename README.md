# 🦉 Zippto Night Owl Analytics

**Are Late-Night (00:00–04:00 IST) Grocery Orders Making or Losing Money?**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-SQL-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Tests](https://img.shields.io/badge/pytest-9%2F9%20passing-10B981)](#testing--validation)

---

## Executive Verdict

> **MODIFY OPERATIONS — DO NOT SCALE AS-IS.**
> Across **29,343 night orders** over the first 8 weeks (28 Sep – 22 Nov 2026), Zippto Night Owl is **margin-negative at −₹21.52/order (total: −₹6.32 Lakhs)**, compared to **+₹97.17/order** during daytime.
> Meanwhile, the randomized **free-delivery experiment (42,000 users)** delivered a pooled **+14.85% lift** in night orders/user (`p = 1.66e-10`), **but novelty decayed sharply from +36.6% (Week 1) to 0.0% (Week 8, p = 0.994)** while destroying **−₹14.16/user** in total (night + day) contribution margin (`p = 8.43e-6`).
>
> **Fastest path to profitability:** End blanket free night delivery (standardizing the ₹25 control fee lowers breakeven from **61.7** to **37.1 orders/store-night**, immediately making Bengaluru and Mumbai profitable) and consolidate dark stores in **Hyderabad (−₹52.14/order)** and **Gurugram (−₹50.65/order)**.

---

## Business Problem

Zippto is a 10-minute grocery delivery company that launched midnight-to-4 AM delivery across four cities (Bengaluru, Mumbai, Gurugram, Hyderabad) in Week 9 (28 Sep 2026). Half of the 42,000 customers were randomly assigned to **free night delivery (₹0)**, while the control group paid **₹25/night order**.

- **CFO's hypothesis:** High night rider payouts (₹58/order) and fixed dark-store operating costs (₹2,300/store-night) make night delivery unprofitable.
- **Growth team's hypothesis:** Night delivery drives customer retention, repeat behavior, and higher order frequency.

This end-to-end project resolves that debate using reproducible data engineering, DuckDB SQL analytics, exact unit-economics accounting, customer-level causal inference, and chronologically validated 28-day demand forecasting.

---

## Key Visual Highlights

| Data Cleaning Pipeline | Night Unit Economics Waterfall |
| :---: | :---: |
| ![Data Quality Reconciliation](reports/figures/01_data_quality_reconciliation.png) | ![Night Unit Economics Waterfall](reports/figures/03_night_unit_economics_waterfall.png) |

| City Night Profitability & Breakeven | Experiment Novelty Decay (Wk 1–8) |
| :---: | :---: |
| ![City Night Profitability](reports/figures/04_city_night_profitability.png) | ![Experiment Novelty Effect](reports/figures/06_experiment_novelty_effect.png) |

![28-Day Night Demand Forecast](reports/figures/07_night_demand_forecast.png)

---

## Answers to All 12 Business Questions

All answers are computed directly by executing DuckDB SQL scripts in [`sql/`](sql/) on cleaned data:

| # | Business Question | Verified Answer | SQL |
|---|---|---|---|
| **Q01** | Delivered orders after cleaning (all 16 weeks) | **316,981** delivered orders | [`q01_delivered_orders.sql`](sql/q01_delivered_orders.sql) |
| **Q02** | Net GMV (GMV minus refunds) by city since launch, ranked | #1 **Bengaluru**: ₹32,123,771.74 · #2 **Mumbai**: ₹29,164,027.49 · #3 **Gurugram**: ₹17,017,372.66 · #4 **Hyderabad**: ₹16,815,852.52 | [`q02_net_gmv_by_city.sql`](sql/q02_net_gmv_by_city.sql) |
| **Q03** | Share of orders since launch that are night orders (%) | **16.89%** (29,343 / 173,726) | [`q03_night_order_share.sql`](sql/q03_night_order_share.sql) |
| **Q04** | Average order value (GMV) for night vs day since launch | **Night:** ₹475.08 · **Day:** ₹575.30 | [`q04_aov_night_day.sql`](sql/q04_aov_night_day.sql) |
| **Q05** | On-time delivery % (within promised mins) since launch | **Night:** 80.31% · **Day:** 66.58% | [`q05_ontime_pct.sql`](sql/q05_ontime_pct.sql) |
| **Q06** | Contribution margin per order (incl. all 896 night store-nights) | **Night:** ₹−21.52/order · **Day:** ₹97.17/order | [`q06_contribution_margin.sql`](sql/q06_contribution_margin.sql) |
| **Q07** | City with most negative CM per night order | **Hyderabad** (₹−52.14 per night order) | [`q07_worst_city_night_cm.sql`](sql/q07_worst_city_night_cm.sql) |
| **Q08** | Night repeat rate (2+ night orders among night users) | **85.72%** (7,687 / 8,968) | [`q08_night_repeat_rate.sql`](sql/q08_night_repeat_rate.sql) |
| **Q09** | Refund rate (refunded GMV as % of GMV) since launch | **Night:** 2.72% · **Day:** 1.81% | [`q09_refund_rate.sql`](sql/q09_refund_rate.sql) |
| **Q10** | Duplicate order rows removed | **3,702** (1,133 exact + 2,569 cross-system/spelling) | [`q10_duplicates_removed.sql`](sql/q10_duplicates_removed.sql) |
| **Q11** | Raw rows with timestamps stamped in UTC | **102,224** rows (30.04% of raw) | [`q11_utc_timestamps.sql`](sql/q11_utc_timestamps.sql) |
| **Q12** | Night orders/assigned user (free_delivery vs control) & % lift | **free_delivery:** 0.7467 · **control:** 0.6501 · **lift:** +14.85% | [`q12_experiment_lift.sql`](sql/q12_experiment_lift.sql) |

---

## Methodology Highlights

### 1. Data Quality & Cleaning ([`reports/data_quality_report.md`](reports/data_quality_report.md))
- **Timezone normalization:** Converted `102,224` UTC (`legacy_pos`) timestamps to `Asia/Kolkata` without shifting `238,025` native IST (`app`) rows. Zero invalid timestamps.
- **City standardization:** Stripped trailing whitespace (`'bengaluru '`, `'hyderabad '`) and mapped 9 non-canonical variants across `102,359` rows — 0 mismatches vs `stores.csv`, `riders.csv`, or non-test `customers.csv`.
- **Deduplication:** Verified zero conflicting normalized `order_id`s; removed `3,702` duplicate rows (`1,133` exact raw + `2,569` cross-system/spelling) while preserving all `-R` refund rows.
- **Refund timing trap caught:** Every refund occurs exactly **360 minutes (6.0 hours)** after its parent order — causing **4,303 refunds** to cross the night/day boundary and **33** to cross the launch boundary. All `10,005` refunds are linked strictly to their original parent `DELIVERED` order via `base_order_id`.
- **Test & cancelled exclusion:** Excluded `900` deduplicated QA test rows (`C_TEST_QA`, GMV = ₹1.00) and `8,661` cancelled orders from delivered-order metrics.

### 2. Unit Economics (`cost_sheet.json` & `cost_rider_by_hour.csv`)
- **Net Revenue** = `0.22 × (GMV − Discount) + Delivery Fee`
- **Contribution Margin** = `Net Revenue − Rider Cost − Packaging (₹7/order) − Store-Night Fixed Cost (₹2,300/store-night)`
- Full Cartesian grid covers **all 16 night-enabled stores × 56 post-launch nights = 896 store-nights (₹20.61 Lakhs)**, including zero-order store-nights if any occur.

### 3. Causal Experiment Analysis (`src/experiment.py`)
- Customer-level inference across all **42,000 assigned users** (`21,098` free delivery vs `20,902` control; 100% fee compliance).
- SRM check passed (`p = 0.339`), city balance passed (`p = 0.492`), pre-launch day orders balanced (`p = 0.826`).
- Novelty-effect decay confirmed via OLS on weekly lift (`slope = −4.26 pp/week`, `R² = 0.81`, `p = 0.0022`).

### 4. Four-Week Demand Forecast (`src/forecasting.py`)
- Strict chronological split: Train `2026-09-28 → 2026-11-08` (42 days), Holdout `2026-11-09 → 2026-11-22` (14 days).
- **Best model:** `Holt-Winters (Damped Additive)` — **RMSE = 20.27**, **MAE = 15.49**, **MAPE = 3.12%** (beating Seasonal Naive baseline RMSE `27.33` and 7-day mean `24.71`).
- **28-day forecast (23 Nov – 20 Dec 2026):** **~14,157 night orders** (~505.6 orders/night), reflecting essentially flat weekday/weekend demand (`524.2` vs `523.4`, `−0.15%`).

---

## Tech Stack

`Python` · `Pandas` · `NumPy` · `DuckDB` · `SQL` · `SciPy` · `Statsmodels` · `Scikit-learn` · `Plotly` · `Streamlit` · `ReportLab` · `Matplotlib` · `pytest`

---

## Project Architecture

```text
Zippto-Night-Owl-Analytics/
├── data/
│   ├── raw/                     # Original dataset (excluded from Git via .gitignore)
│   └── processed/               # Cleaned parquet tables & audit JSON
├── sql/                         # 12 individual DuckDB SQL files + all_queries.sql
├── src/
│   ├── config.py                # Paths, timezone constants & cost loaders
│   ├── data_cleaning.py         # Reproducible cleaning pipeline + DQ report
│   ├── analytics.py             # SQL execution, unit economics & customer trends
│   ├── experiment.py            # Balance checks, A/B tests & novelty-effect OLS
│   ├── forecasting.py           # Chronological holdout & 28-day forecast
│   ├── ai_assistant.py          # Safe curated Ask-the-Data query router
│   ├── build_reports.py         # Publication charts, CFO Memo & Final Report PDFs
│   ├── build_notebooks.py       # Portfolio Jupyter notebook generator
│   └── run_pipeline.py          # End-to-end orchestrator
├── dashboard/
│   ├── app.py                   # Interactive 8-view Streamlit dashboard
│   └── components.py            # Executive theme, KPI cards & global filters
├── notebooks/                   # Reproducible EDA, experiment & forecast notebooks
├── reports/
│   ├── figures/                 # High-resolution analytical figures
│   ├── data_quality_report.md   # Detailed cleaning audit
│   ├── answers_12_questions.md  # Full SQL queries & result tables
│   ├── Zippto_Night_Owl_CFO_Memo.pdf
│   └── Zippto_Night_Owl_Final_Report.pdf
├── outputs/                     # CSV/JSON analytical outputs
├── tests/
│   └── test_analytics.py        # 9 automated pytest validation checks
├── requirements.txt
└── README.md
```

---

## Deliverables & Links

- **GitHub Repository:** [github.com/kumarankit79/zippto-night-owl-analytics](https://github.com/kumarankit79/zippto-night-owl-analytics)
- **One-Page CFO Memo (PDF):** [`reports/Zippto_Night_Owl_CFO_Memo.pdf`](reports/Zippto_Night_Owl_CFO_Memo.pdf)
- **Comprehensive Final Report (PDF):** [`reports/Zippto_Night_Owl_Final_Report.pdf`](reports/Zippto_Night_Owl_Final_Report.pdf)
- **Data Quality Audit:** [`reports/data_quality_report.md`](reports/data_quality_report.md)
- **12 Business Questions & SQL:** [`reports/answers_12_questions.md`](reports/answers_12_questions.md)
- **Live Streamlit Dashboard:** *(Deploy via Streamlit Community Cloud pointing to `dashboard/app.py`)*

---

## Setup & Reproduction

```bash
# 1. Clone repository
git clone https://github.com/kumarankit79/zippto-night-owl-analytics.git
cd zippto-night-owl-analytics

# 2. Install dependencies
pip install -r requirements.txt

# 3. Place the Zippto Night Owl v1.1 dataset files into data/raw/
#    (orders.csv, customers.csv, stores.csv, riders.csv,
#     experiment_assignment.csv, cost_sheet.json, cost_rider_by_hour.csv)

# 4. Run full end-to-end pipeline, reports & notebooks
python -m src.run_pipeline
python -m src.build_reports
python -m src.build_notebooks

# 5. Run automated validation tests
pytest -v

# 6. Launch interactive Streamlit dashboard
streamlit run dashboard/app.py
```

---

## Testing & Validation

Run `pytest -v` to verify all 9 core invariants:
- Raw-to-delivered row count reconciliation
- Unique `order_id`s and zero leaked test/cancelled orders
- 100% city normalization accuracy against dimension tables
- `Asia/Kolkata` timezone integrity & zero pre-launch night orders
- Exact `-R` refund linkage & net GMV math
- Full 896 store-night cost grid & contribution margin formula
- Experiment group integrity & 100% delivery-fee compliance
- DuckDB tables & output artifact existence
- 28-day forecast validity (non-NaN, non-negative, valid 95% intervals)

---

## Security Note (Ask the Data)

The optional `Ask the Data` page in Streamlit never executes arbitrary user-generated SQL. Questions are routed safely to a curated allow-list of read-only DuckDB analytical queries. Optional LLM keys are read solely from environment variables (`OPENAI_API_KEY` / `GEMINI_API_KEY`) and are never committed to Git.

---

*Author: Ankit Kumar ([`@kumarankit79`](https://github.com/kumarankit79))*
