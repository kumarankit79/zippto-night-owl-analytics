"""Shared UI theme, KPI card components, Plotly styling, and cached data loaders."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.io as pio
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import DATA_PROCESSED_DIR, OUTPUTS_DIR

# Executive color palette — crisp dark-slate & electric indigo / teal / amber / coral
PALETTE = {
    "night": "#4F46E5",       # Indigo
    "day": "#0EA5E9",         # Sky Blue
    "positive": "#10B981",    # Emerald
    "negative": "#EF4444",    # Coral Red
    "warning": "#F59E0B",     # Amber
    "neutral": "#64748B",     # Slate
    "control": "#475569",     # Dark Slate
    "treatment": "#6366F1",   # Bright Indigo
    "bg_card": "#FFFFFF",
    "border": "#E2E8F0",
    "text_dark": "#0F172A",
    "text_muted": "#64748B",
}

CITY_COLORS = {
    "Bengaluru": "#4F46E5",
    "Mumbai": "#0EA5E9",
    "Gurugram": "#F59E0B",
    "Hyderabad": "#10B981",
}


def apply_custom_theme() -> None:
    """Inject modern CSS styling and configure default Plotly layout."""
    pio.templates.default = "plotly_white"
    st.markdown(
        """
        <style>
        .main .block-container {
            padding-top: 1.4rem;
            padding-bottom: 2rem;
            max-width: 1380px;
        }
        [data-testid="stSidebar"] {
            background-color: #0F172A;
            color: #F8FAFC;
        }
        [data-testid="stSidebar"] * {
            color: #E2E8F0;
        }
        [data-testid="stSidebar"] .stSelectbox label,
        [data-testid="stSidebar"] .stMultiSelect label,
        [data-testid="stSidebar"] .stRadio label,
        [data-testid="stSidebar"] .stDateInput label {
            color: #CBD5E1 !important;
            font-weight: 600;
            font-size: 0.82rem;
            letter-spacing: 0.02em;
        }
        [data-testid="stSidebar"] div[data-baseweb="select"] > div {
            background-color: #1E293B;
            border-color: #334155;
            color: #F8FAFC;
        }
        [data-testid="stSidebar"] input {
            color: #0F172A;
        }
        .kpi-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1rem 1.15rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
            height: 100%;
        }
        .kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
            margin-bottom: 0.35rem;
        }
        .kpi-value {
            font-size: 1.55rem;
            font-weight: 700;
            color: #0F172A;
            line-height: 1.2;
        }
        .kpi-value.pos { color: #059669; }
        .kpi-value.neg { color: #DC2626; }
        .kpi-sub {
            font-size: 0.78rem;
            color: #64748B;
            margin-top: 0.3rem;
        }
        .section-banner {
            background: linear-gradient(135deg, #0F172A 0%, #1E1B4B 60%, #312E81 100%);
            color: #FFFFFF;
            border-radius: 14px;
            padding: 1.3rem 1.6rem;
            margin-bottom: 1.2rem;
        }
        .section-banner h1 {
            color: #FFFFFF !important;
            font-size: 1.65rem;
            font-weight: 700;
            margin: 0 0 0.25rem 0;
        }
        .section-banner p {
            color: #CBD5E1;
            font-size: 0.92rem;
            margin: 0;
        }
        .callout-box {
            background: #F8FAFC;
            border-left: 4px solid #4F46E5;
            border-radius: 6px;
            padding: 0.85rem 1rem;
            margin: 0.6rem 0 1rem 0;
            font-size: 0.9rem;
            color: #1E293B;
        }
        .callout-box.warn {
            border-left-color: #EF4444;
            background: #FEF2F2;
        }
        .callout-box.good {
            border-left-color: #10B981;
            background: #ECFDF5;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, subtitle: str = "", tone: str = "") -> str:
    tone_cls = f" {tone}" if tone in ("pos", "neg") else ""
    return (
        f'<div class="kpi-card">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value{tone_cls}">{value}</div>'
        f'<div class="kpi-sub">{subtitle}</div>'
        f'</div>'
    )


def page_header(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="section-banner"><h1>{title}</h1><p>{subtitle}</p></div>',
        unsafe_allow_html=True,
    )


def style_fig(fig, height: int = 380, margin_t: int = 50):
    fig.update_layout(
        height=height,
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color="#1E293B"),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        margin=dict(l=40, r=24, t=margin_t, b=40),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        title_font=dict(size=14, color="#0F172A"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#CBD5E1")
    fig.update_yaxes(gridcolor="#F1F5F9", linecolor="#CBD5E1")
    return fig


def fmt_inr(val: float, decimals: int = 0) -> str:
    sign = "-" if val < 0 else ""
    abs_v = abs(val)
    if abs_v >= 1e7:
        return f"{sign}₹{abs_v / 1e7:.2f} Cr"
    if abs_v >= 1e5:
        return f"{sign}₹{abs_v / 1e5:.2f} L"
    return f"{sign}₹{abs_v:,.{decimals}f}"


@st.cache_resource(show_spinner=False)
def load_all_data() -> dict:
    """Load processed parquet datasets and precomputed JSON/CSV artifacts."""
    delivered = pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")
    delivered["order_date"] = pd.to_datetime(delivered["order_date_ist"]).dt.date

    store_nights = pd.read_parquet(DATA_PROCESSED_DIR / "store_nights.parquet")
    store_nights["order_date"] = pd.to_datetime(store_nights["order_date_ist"]).dt.date

    customers = pd.read_parquet(DATA_PROCESSED_DIR / "customers_enriched.parquet")
    audit = json.loads((DATA_PROCESSED_DIR / "data_quality_summary.json").read_text(encoding="utf-8"))
    experiment = json.loads((OUTPUTS_DIR / "experiment_results.json").read_text(encoding="utf-8"))
    forecast_metrics = json.loads((OUTPUTS_DIR / "forecast_metrics.json").read_text(encoding="utf-8"))
    forecast_28d = pd.read_csv(DATA_PROCESSED_DIR / "forecast_28d.csv")
    hist_daily = pd.read_csv(DATA_PROCESSED_DIR / "night_daily_history.csv")
    answers_12 = pd.read_csv(OUTPUTS_DIR / "answers_12_questions.csv")
    return {
        "delivered": delivered,
        "store_nights": store_nights,
        "customers": customers,
        "audit": audit,
        "experiment": experiment,
        "forecast_metrics": forecast_metrics,
        "forecast_28d": forecast_28d,
        "hist_daily": hist_daily,
        "answers_12": answers_12,
    }


def apply_order_filters(
    df: pd.DataFrame,
    cities: list[str],
    hour_bands: list[str],
    date_range: tuple,
    exp_groups: list[str],
    since_launch_only: bool = True,
) -> pd.DataFrame:
    out = df
    if since_launch_only:
        out = out.loc[out["since_launch"]]
    if cities:
        out = out.loc[out["city"].isin(cities)]
    if hour_bands:
        out = out.loc[out["hour_band"].isin(hour_bands)]
    if exp_groups:
        out = out.loc[out["experiment_group"].isin(exp_groups)]
    if len(date_range) == 2:
        start_d, end_d = date_range
        out = out.loc[(out["order_date"] >= start_d) & (out["order_date"] <= end_d)]
    return out
