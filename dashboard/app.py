"""Zippto Night Owl Analytics — Interactive Executive Streamlit Dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dashboard.components import (
    CITY_COLORS,
    PALETTE,
    apply_custom_theme,
    apply_order_filters,
    fmt_inr,
    kpi_card,
    load_all_data,
    page_header,
    style_fig,
)
from src.ai_assistant import answer_question, is_llm_configured

st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

apply_custom_theme()


def _safe_load():
    try:
        return load_all_data()
    except Exception as exc:
        st.error(f"Could not load processed analytics datasets: {exc}")
        st.info("Run `python -m src.run_pipeline` to generate all processed tables and outputs.")
        st.stop()


data = _safe_load()
delivered = data["delivered"]
store_nights = data["store_nights"]
customers = data["customers"]
audit = data["audit"]
experiment = data["experiment"]
fc_metrics = data["forecast_metrics"]
fc_28d = data["forecast_28d"]
hist_daily = data["hist_daily"]
answers_12 = data["answers_12"]

# ---------------------------------------------------------------------------
# Sidebar Navigation & Global Filters
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🦉 Zippto Night Owl")
    st.caption("Midnight–4 AM Delivery Economics & Experiment Analytics")
    st.markdown("---")

    page = st.radio(
        "Navigate",
        [
            "Executive Overview",
            "Data Quality",
            "Unit Economics",
            "Customer Analysis",
            "Experiment Analysis",
            "Demand Forecast",
            "Ask the Data",
            "12 Business Questions",
        ],
        index=0,
    )

    st.markdown("---")
    st.markdown("#### Global Filters")

    all_cities = sorted(delivered["city"].unique().tolist())
    sel_cities = st.multiselect("City", options=all_cities, default=all_cities)

    band_order = [
        "00-04 (Night)",
        "04-06 (Early Morning)",
        "06-12 (Morning)",
        "12-17 (Afternoon)",
        "17-22 (Evening Peak)",
        "22-24 (Late Evening)",
    ]
    available_bands = [b for b in band_order if b in delivered["hour_band"].unique()]
    sel_bands = st.multiselect("Hour Band (IST)", options=available_bands, default=available_bands)

    post_min = delivered.loc[delivered["since_launch"], "order_date"].min()
    post_max = delivered.loc[delivered["since_launch"], "order_date"].max()
    sel_dates = st.date_input(
        "Date Range (Since Launch)",
        value=(post_min, post_max),
        min_value=delivered["order_date"].min(),
        max_value=post_max,
    )
    if not isinstance(sel_dates, tuple):
        sel_dates = (sel_dates, sel_dates)

    all_groups = ["free_delivery", "control"]
    sel_groups = st.multiselect("Experiment Group", options=all_groups, default=all_groups)

    st.markdown("---")
    st.caption("Launch: 28 Sep 2026 (Wk 9) | Data: 3 Aug–22 Nov 2026 (16 Weeks)")

# Apply global filters to post-launch delivered orders and full 16-week span where relevant
flt_post = apply_order_filters(delivered, sel_cities, sel_bands, sel_dates, sel_groups, since_launch_only=True)
flt_all = apply_order_filters(delivered, sel_cities, sel_bands, sel_dates, sel_groups, since_launch_only=False)

# Filter store-nights by selected cities and dates for exact profitability reconciliation
sn_flt = store_nights.copy()
if sel_cities:
    sn_flt = sn_flt.loc[sn_flt["city"].isin(sel_cities)]
if len(sel_dates) == 2:
    sn_flt = sn_flt.loc[(sn_flt["order_date"] >= sel_dates[0]) & (sn_flt["order_date"] <= sel_dates[1])]


# ---------------------------------------------------------------------------
# PAGE 1: EXECUTIVE OVERVIEW
# ---------------------------------------------------------------------------
if page == "Executive Overview":
    page_header(
        "Zippto Night Owl Analytics — Executive Overview",
        "Are midnight-to-4 AM grocery orders making or losing money? Evidence across 16 weeks, 4 cities, and 42,000 randomized users.",
    )

    if flt_post.empty:
        st.warning("No orders match the current filter selection. Please widen your filters.")
        st.stop()

    total_orders = len(flt_post)
    net_gmv = flt_post["net_gmv"].sum()
    gross_gmv = flt_post["gmv"].sum()
    aov = flt_post["gmv"].mean()
    night_sub = flt_post.loc[flt_post["is_night"]]
    night_share = 100.0 * len(night_sub) / total_orders if total_orders else 0.0
    ontime_pct = 100.0 * flt_post["is_on_time"].mean()

    # Exact CM with full store-night fixed cost only when Night band isn't filtered out and full groups are selected
    use_full_sn = ("00-04 (Night)" in sel_bands) and (len(sel_groups) == 2)
    if use_full_sn:
        total_cm = (
            flt_post["net_revenue"].sum()
            - flt_post["rider_cost"].sum()
            - flt_post["packaging_cost"].sum()
            - sn_flt["store_night_cost"].sum()
        )
    else:
        total_cm = flt_post["contribution_margin"].sum()
    cm_per_order = total_cm / total_orders if total_orders else 0.0

    if len(night_sub) > 0:
        n_cust_cnt = night_sub.groupby("customer_id").size()
        night_repeat_pct = 100.0 * (n_cust_cnt >= 2).sum() / len(n_cust_cnt)
    else:
        night_repeat_pct = 0.0

    # KPI Row
    c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
    with c1:
        st.markdown(kpi_card("Delivered Orders", f"{total_orders:,}", "Since launch (filtered)"), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Net GMV", fmt_inr(net_gmv), f"Gross: {fmt_inr(gross_gmv)}"), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Avg Order Value", f"₹{aov:,.0f}", "Gross GMV / order"), unsafe_allow_html=True)
    with c4:
        tone = "pos" if cm_per_order >= 0 else "neg"
        st.markdown(kpi_card("CM / Order", f"₹{cm_per_order:,.2f}", f"Total: {fmt_inr(total_cm)}", tone=tone), unsafe_allow_html=True)
    with c5:
        st.markdown(kpi_card("Night Share", f"{night_share:.1f}%", f"{len(night_sub):,} night orders"), unsafe_allow_html=True)
    with c6:
        st.markdown(kpi_card("Night Repeat", f"{night_repeat_pct:.1f}%", "2+ night orders"), unsafe_allow_html=True)
    with c7:
        st.markdown(kpi_card("On-Time SLA", f"{ontime_pct:.1f}%", "Within promised mins"), unsafe_allow_html=True)

    st.markdown("")

    # Executive Headline Callout (computed dynamically on full post-launch dataset)
    full_night = delivered.loc[delivered["since_launch"] & delivered["is_night"]]
    full_night_cm = (
        full_night["net_revenue"].sum()
        - full_night["rider_cost"].sum()
        - full_night["packaging_cost"].sum()
        - store_nights["store_night_cost"].sum()
    )
    full_night_cm_po = full_night_cm / len(full_night)
    full_day = delivered.loc[delivered["since_launch"] & ~delivered["is_night"]]
    full_day_cm_po = full_day["contribution_margin"].mean()
    exp_lift = experiment["night_orders_per_user"]["relative_lift_pct"]
    callout_cls = "good" if full_night_cm_po >= 0 else "warn"
    verdict = "MARGIN-POSITIVE" if full_night_cm_po >= 0 else "MARGIN-NEGATIVE"
    st.markdown(
        f'<div class="callout-box {callout_cls}">'
        f'<strong>Headline Finding (Full Post-Launch Period):</strong> Night delivery (00:00–04:00 IST) is currently '
        f'<strong>{verdict}</strong> at <strong>₹{full_night_cm_po:,.2f}/order</strong> (total: <strong>{fmt_inr(full_night_cm)}</strong>) '
        f'versus <strong>₹{full_day_cm_po:,.2f}/order</strong> during daytime. '
        f'Meanwhile, free night delivery lifted night order frequency by <strong>+{exp_lift:.2f}%</strong> '
        f'(p = {experiment["night_orders_per_user"]["p_value"]:.2e}). See <em>Unit Economics</em> & <em>Experiment Analysis</em> for the city-by-city profitability breakdown and CFO recommendation.'
        f'</div>',
        unsafe_allow_html=True,
    )

    col_l, col_r = st.columns(2)
    with col_l:
        nd = flt_post.groupby("day_part", as_index=False).agg(orders=("order_id", "count"), net_gmv=("net_gmv", "sum"))
        fig_nd = px.bar(
            nd, x="day_part", y="orders", color="day_part",
            color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
            text="orders",
            title="Night vs Day Delivered Orders (Filtered Post-Launch)",
        )
        fig_nd.update_traces(texttemplate="%{text:,}", textposition="outside")
        fig_nd.update_layout(showlegend=False, xaxis_title="", yaxis_title="Delivered Orders")
        st.plotly_chart(style_fig(fig_nd, height=340), use_container_width=True)

    with col_r:
        wk_trend = (
            delivered.loc[delivered["city"].isin(sel_cities) & delivered["hour_band"].isin(sel_bands) & delivered["experiment_group"].isin(sel_groups)]
            .groupby(["week_number", "day_part"], as_index=False)
            .agg(net_gmv=("net_gmv", "sum"))
        )
        wk_trend["net_gmv_lakhs"] = wk_trend["net_gmv"] / 1e5
        fig_wk = px.line(
            wk_trend, x="week_number", y="net_gmv_lakhs", color="day_part",
            markers=True,
            color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
            title="Weekly Net GMV Trend — All 16 Weeks (₹ Lakhs)",
        )
        fig_wk.add_vline(x=8.5, line_dash="dash", line_color="#64748B", annotation_text="Launch (Wk 9)")
        fig_wk.update_layout(xaxis_title="Week Number", yaxis_title="Net GMV (₹ Lakhs)")
        st.plotly_chart(style_fig(fig_wk, height=340), use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        city_cm = flt_post.groupby(["city", "day_part"], as_index=False).agg(
            orders=("order_id", "count"),
            cm=("contribution_margin", "sum"),
        )
        city_cm["cm_per_order"] = city_cm["cm"] / city_cm["orders"]
        fig_ccm = px.bar(
            city_cm, x="city", y="cm_per_order", color="day_part", barmode="group",
            color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
            text=city_cm["cm_per_order"].map(lambda v: f"₹{v:.1f}"),
            title="Contribution Margin per Order by City (Night vs Day)",
        )
        fig_ccm.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig_ccm.update_traces(textposition="outside")
        fig_ccm.update_layout(xaxis_title="", yaxis_title="CM / Order (₹)")
        st.plotly_chart(style_fig(fig_ccm, height=350), use_container_width=True)

    with col_b:
        cm_comp = flt_post.groupby("day_part", as_index=False).agg(
            net_rev=("net_revenue", "mean"),
            rider=("rider_cost", "mean"),
            pkg=("packaging_cost", "mean"),
            store=("allocated_night_store_cost", "mean"),
            cm=("contribution_margin", "mean"),
        )
        cm_long = cm_comp.melt(
            id_vars="day_part",
            value_vars=["net_rev", "rider", "pkg", "store", "cm"],
            var_name="Component",
            value_name="INR",
        )
        label_map = {
            "net_rev": "Net Revenue",
            "rider": "Rider Cost",
            "pkg": "Packaging",
            "store": "Store-Night Cost",
            "cm": "Contribution Margin",
        }
        cm_long["Component"] = cm_long["Component"].map(label_map)
        fig_cmp = px.bar(
            cm_long, x="Component", y="INR", color="day_part", barmode="group",
            color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
            text=cm_long["INR"].map(lambda v: f"₹{v:.1f}"),
            title="Unit Economics Per Order Comparison (Night vs Day)",
        )
        fig_cmp.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig_cmp.update_traces(textposition="outside")
        fig_cmp.update_layout(xaxis_title="", yaxis_title="₹ per Order")
        st.plotly_chart(style_fig(fig_cmp, height=350), use_container_width=True)

    # Order trends by hour
    hr = flt_post.groupby(["order_hour_ist", "day_part"], as_index=False).agg(orders=("order_id", "count"))
    fig_hr = px.bar(
        hr, x="order_hour_ist", y="orders", color="day_part",
        color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
        title="Delivered Orders by Hour of Day (IST)",
    )
    fig_hr.update_layout(xaxis=dict(dtick=1, title="Hour of Day (IST)"), yaxis_title="Delivered Orders")
    st.plotly_chart(style_fig(fig_hr, height=320), use_container_width=True)


# ---------------------------------------------------------------------------
# PAGE 2: DATA QUALITY
# ---------------------------------------------------------------------------
elif page == "Data Quality":
    page_header(
        "Data Quality & Cleaning Audit",
        "Complete lineage from raw orders.csv (340,249 rows) to validated delivered orders with zero conflicting records.",
    )

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.markdown(kpi_card("Raw Rows", f"{audit['raw_row_count']:,}", f"{audit['raw_unique_order_ids']:,} unique order IDs"), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Delivered (Clean)", f"{audit['final_delivered_orders_all_16_weeks']:,}", "All 16 weeks", tone="pos"), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Duplicates Removed", f"{audit['duplicates_removed_total']:,}", f"{audit['raw_exact_duplicate_rows']:,} exact + {audit['cross_system_or_spelling_duplicates_removed']:,} cross-sys"), unsafe_allow_html=True)
    with c4:
        st.markdown(kpi_card("UTC Timestamps", f"{audit['utc_timestamp_rows_raw']:,}", f"{100*audit['utc_timestamp_rows_raw']/audit['raw_row_count']:.1f}% of raw"), unsafe_allow_html=True)
    with c5:
        st.markdown(kpi_card("Refunds Linked", f"{audit['refund_rows_identified_dedup']:,}", f"{audit['refunds_crossing_night_day_boundary']:,} cross night/day!"), unsafe_allow_html=True)

    st.markdown(
        f'<div class="callout-box">'
        f'<strong>Critical Refund Timing Trap Caught:</strong> Every refund in raw data occurs exactly '
        f'<strong>{audit["refund_delay_minutes_mean"]:.0f} minutes (6.0 hours)</strong> after its parent order. '
        f'Without linking <code>-R</code> rows to parent delivered orders, <strong>{audit["refunds_crossing_night_day_boundary"]:,}</strong> refunds '
        f'would cross the night/day boundary and <strong>{audit["refunds_crossing_launch_boundary"]:,}</strong> would cross the launch boundary!'
        f'</div>',
        unsafe_allow_html=True,
    )

    col_l, col_r = st.columns(2)
    with col_l:
        rec = audit["row_reconciliation_check"]
        fig_wf = go.Figure(go.Waterfall(
            orientation="v",
            measure=["absolute", "relative", "relative", "relative", "relative", "total"],
            x=["Raw Rows", "Duplicates", "Test Orders", "Cancelled", "Refund Rows<br>(Linked)", "Clean<br>Delivered"],
            y=[
                rec["raw"],
                -audit["duplicates_removed_total"],
                -audit["test_rows_excluded_after_dedup"],
                -audit["cancelled_rows_excluded_dedup"],
                -audit["refund_rows_identified_dedup"],
                rec["equals_delivered"],
            ],
            text=[
                f"{rec['raw']:,}",
                f"-{audit['duplicates_removed_total']:,}",
                f"-{audit['test_rows_excluded_after_dedup']:,}",
                f"-{audit['cancelled_rows_excluded_dedup']:,}",
                f"-{audit['refund_rows_identified_dedup']:,}",
                f"{rec['equals_delivered']:,}",
            ],
            textposition="outside",
            decreasing={"marker": {"color": PALETTE["negative"]}},
            increasing={"marker": {"color": PALETTE["positive"]}},
            totals={"marker": {"color": PALETTE["night"]}},
        ))
        fig_wf.update_layout(title="Raw-to-Cleaned Row Reconciliation Waterfall", yaxis_title="Row Count")
        st.plotly_chart(style_fig(fig_wf, height=370), use_container_width=True)

    with col_r:
        tz_df = pd.DataFrame({
            "Source / Timezone": ["legacy_pos (UTC → IST)", "app (Native IST)"],
            "Raw Rows": [audit["utc_timestamp_rows_raw"], audit["ist_timestamp_rows_raw"]],
        })
        fig_tz = px.pie(
            tz_df, names="Source / Timezone", values="Raw Rows", hole=0.52,
            color_discrete_sequence=[PALETTE["warning"], PALETTE["day"]],
            title="Raw Timestamp Source Breakdown (UTC vs IST)",
        )
        fig_tz.update_traces(textinfo="percent+value")
        st.plotly_chart(style_fig(fig_tz, height=370), use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        city_norm_df = pd.DataFrame(audit["city_normalization_breakdown"])
        city_norm_df["city_raw_display"] = city_norm_df["city_raw"].apply(repr)
        fig_cn = px.bar(
            city_norm_df, y="city_raw_display", x="rows_standardized", color="city",
            orientation="h", color_discrete_map=CITY_COLORS,
            title=f"City Name Standardization ({audit['city_rows_standardized']:,} rows fixed)",
        )
        fig_cn.update_layout(yaxis=dict(categoryorder="total ascending", title="Raw String"), xaxis_title="Rows Standardized")
        st.plotly_chart(style_fig(fig_cn, height=360), use_container_width=True)

    with col_b:
        st.markdown("#### Cleaning Audit Table")
        audit_tbl = pd.DataFrame([
            ("Raw rows in orders.csv", f"{audit['raw_row_count']:,}"),
            ("Unique raw order_ids", f"{audit['raw_unique_order_ids']:,}"),
            ("Exact raw duplicate rows", f"{audit['raw_exact_duplicate_rows']:,}"),
            ("Cross-system / spelling duplicates", f"{audit['cross_system_or_spelling_duplicates_removed']:,}"),
            ("Total duplicate rows removed", f"{audit['duplicates_removed_total']:,}"),
            ("Conflicting duplicate IDs after norm", f"{audit['conflicting_duplicate_order_ids_after_norm']}"),
            ("Test rows excluded (post-dedup)", f"{audit['test_rows_excluded_after_dedup']:,}"),
            ("Cancelled orders excluded (post-dedup)", f"{audit['cancelled_rows_excluded_dedup']:,}"),
            ("Refund rows identified & linked", f"{audit['refund_rows_identified_dedup']:,}"),
            ("Unmatched refund rows", f"{audit['refund_unmatched_count']}"),
            ("Invalid timestamps", f"{audit['invalid_timestamps']}"),
            ("City mismatches vs stores/riders/customers", f"{audit['city_mismatch_store_after_clean']} / {audit['city_mismatch_rider_after_clean']} / {audit['city_mismatch_customer_after_clean']}"),
            ("Zero-order night store-nights", f"{audit['zero_order_store_nights']} / {audit['total_night_store_nights']}"),
            ("Final delivered orders (16 weeks)", f"{audit['final_delivered_orders_all_16_weeks']:,}"),
        ], columns=["Audit Check", "Verified Value"])
        st.dataframe(audit_tbl, use_container_width=True, hide_index=True, height=340)

    st.markdown("#### Missing Values: Raw vs Cleaned Delivered Orders")
    mv_df = pd.DataFrame([
        {"Column": k, "Raw Missing": v, "Cleaned Delivered Missing": audit["missing_values_delivered_after"].get(k, 0)}
        for k, v in audit["missing_values_raw"].items()
    ])
    st.dataframe(mv_df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# PAGE 3: UNIT ECONOMICS
# ---------------------------------------------------------------------------
elif page == "Unit Economics":
    page_header(
        "Unit Economics & Contribution Margin",
        "Exact P&L built from cost_sheet.json (22% gross margin, ₹7 packaging, ₹2,300/store-night) and hourly rider costs.",
    )

    if flt_post.empty:
        st.warning("No orders match the current filter selection.")
        st.stop()

    net_rev = flt_post["net_revenue"].sum()
    discounts = flt_post["discount"].sum()
    rider = flt_post["rider_cost"].sum()
    pkg = flt_post["packaging_cost"].sum()
    store_fixed = sn_flt["store_night_cost"].sum() if ("00-04 (Night)" in sel_bands and len(sel_groups) == 2) else flt_post["allocated_night_store_cost"].sum()
    total_cm = net_rev - rider - pkg - store_fixed
    cm_po = total_cm / len(flt_post)

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        st.markdown(kpi_card("Net Revenue", fmt_inr(net_rev), f"₹{net_rev/len(flt_post):.2f}/order"), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Discounts", fmt_inr(discounts), f"₹{discounts/len(flt_post):.2f}/order"), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Rider Costs", fmt_inr(rider), f"₹{rider/len(flt_post):.2f}/order"), unsafe_allow_html=True)
    with c4:
        st.markdown(kpi_card("Packaging", fmt_inr(pkg), f"₹{pkg/len(flt_post):.2f}/order"), unsafe_allow_html=True)
    with c5:
        st.markdown(kpi_card("Store-Night Costs", fmt_inr(store_fixed), f"{len(sn_flt)} store-nights"), unsafe_allow_html=True)
    with c6:
        st.markdown(kpi_card("Contribution Margin", fmt_inr(total_cm), f"₹{cm_po:,.2f}/order", tone="pos" if total_cm >= 0 else "neg"), unsafe_allow_html=True)

    # Waterfall for Night Orders specifically (filtered by city/dates/group)
    night_flt = flt_post.loc[flt_post["is_night"]]
    col_l, col_r = st.columns(2)
    with col_l:
        if not night_flt.empty:
            n_orders = len(night_flt)
            goods_m = 0.22 * (night_flt["gmv"] - night_flt["discount"]).sum() / n_orders
            del_fee = night_flt["delivery_fee"].sum() / n_orders
            r_po = night_flt["rider_cost"].sum() / n_orders
            p_po = night_flt["packaging_cost"].sum() / n_orders
            s_po = (sn_flt["store_night_cost"].sum() / n_orders) if len(sel_groups) == 2 else night_flt["allocated_night_store_cost"].mean()
            cm_n = goods_m + del_fee - r_po - p_po - s_po
            fig_nwf = go.Figure(go.Waterfall(
                measure=["relative", "relative", "relative", "relative", "relative", "total"],
                x=["Goods Margin<br>(22%)", "Delivery Fee", "Rider Cost", "Packaging", "Store-Night<br>Fixed", "Night CM<br>/ Order"],
                y=[goods_m, del_fee, -r_po, -p_po, -s_po, cm_n],
                text=[f"₹{v:.1f}" for v in [goods_m, del_fee, -r_po, -p_po, -s_po, cm_n]],
                textposition="outside",
                increasing={"marker": {"color": PALETTE["positive"]}},
                decreasing={"marker": {"color": PALETTE["negative"]}},
                totals={"marker": {"color": PALETTE["night"] if cm_n >= 0 else "#B91C1C"}},
            ))
            fig_nwf.update_layout(title="Night Order Unit Economics Waterfall (₹ / Order)", yaxis_title="₹ per Order")
            st.plotly_chart(style_fig(fig_nwf, height=370), use_container_width=True)
        else:
            st.info("Select the `00-04 (Night)` hour band to view the Night Unit Economics waterfall.")

    with col_r:
        hr_cm = flt_post.groupby(["order_hour_ist", "day_part"], as_index=False).agg(
            orders=("order_id", "count"),
            cm_per_order=("contribution_margin", "mean"),
        )
        fig_hcm = px.bar(
            hr_cm, x="order_hour_ist", y="cm_per_order", color="day_part",
            color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
            title="Contribution Margin per Order by Hour (IST)",
        )
        fig_hcm.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig_hcm.update_layout(xaxis=dict(dtick=1, title="Hour of Day (IST)"), yaxis_title="CM / Order (₹)")
        st.plotly_chart(style_fig(fig_hcm, height=370), use_container_width=True)

    # City-wise Night Margin & Breakeven
    st.markdown("#### City-Wise Night Profitability & Store-Night Breakeven Analysis")
    night_city_base = delivered.loc[delivered["since_launch"] & delivered["is_night"] & delivered["city"].isin(sel_cities) & delivered["experiment_group"].isin(sel_groups)]
    if len(sel_dates) == 2:
        night_city_base = night_city_base.loc[(night_city_base["order_date"] >= sel_dates[0]) & (night_city_base["order_date"] <= sel_dates[1])]

    if not night_city_base.empty:
        c_ord = night_city_base.groupby("city", as_index=False).agg(
            night_orders=("order_id", "count"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            avg_delivery_fee=("delivery_fee", "mean"),
            avg_gmv=("gmv", "mean"),
            alloc_store_cost=("allocated_night_store_cost", "sum"),
        )
        c_sn = sn_flt.groupby("city", as_index=False).agg(store_nights=("store_night_cost", "count"), full_store_cost=("store_night_cost", "sum"))
        c_econ = c_ord.merge(c_sn, on="city", how="left")
        c_econ["store_cost_used"] = c_econ["full_store_cost"] if len(sel_groups) == 2 else c_econ["alloc_store_cost"]
        c_econ["total_cm"] = c_econ["net_revenue"] - c_econ["rider_cost"] - c_econ["packaging_cost"] - c_econ["store_cost_used"]
        c_econ["cm_per_order"] = c_econ["total_cm"] / c_econ["night_orders"]
        c_econ["var_cm_per_order"] = (c_econ["net_revenue"] - c_econ["rider_cost"] - c_econ["packaging_cost"]) / c_econ["night_orders"]
        c_econ["orders_per_sn"] = c_econ["night_orders"] / c_econ["store_nights"]
        c_econ["breakeven_orders_per_sn"] = np.where(c_econ["var_cm_per_order"] > 0, 2300.0 / c_econ["var_cm_per_order"], np.inf)

        col_c1, col_c2 = st.columns(2)
        with col_c1:
            fig_ce = px.bar(
                c_econ.sort_values("cm_per_order"),
                x="city", y="cm_per_order", color="cm_per_order",
                color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
                text=c_econ.sort_values("cm_per_order")["cm_per_order"].map(lambda v: f"₹{v:.2f}"),
                title="Night Contribution Margin per Order by City",
            )
            fig_ce.add_hline(y=0, line_color="#0F172A", line_width=1)
            fig_ce.update_traces(textposition="outside")
            fig_ce.update_layout(coloraxis_showscale=False, xaxis_title="", yaxis_title="CM / Night Order (₹)")
            st.plotly_chart(style_fig(fig_ce, height=340), use_container_width=True)

        with col_c2:
            sn_store = sn_flt.groupby(["city", "store_id"], as_index=False).agg(
                night_orders=("night_orders", "sum"),
                store_nights=("store_night_cost", "count"),
                store_night_cm=("store_night_cm", "sum"),
            )
            sn_store["orders_per_sn"] = sn_store["night_orders"] / sn_store["store_nights"]
            sn_store["cm_per_order"] = sn_store["store_night_cm"] / sn_store["night_orders"].clip(lower=1)
            fig_st = px.scatter(
                sn_store, x="orders_per_sn", y="cm_per_order", color="city", size="night_orders",
                hover_data=["store_id", "night_orders", "store_night_cm"],
                color_discrete_map=CITY_COLORS,
                title="Store-Night Efficiency: Orders/Store-Night vs CM/Order",
            )
            fig_st.add_hline(y=0, line_dash="dash", line_color="#EF4444")
            fig_st.update_layout(xaxis_title="Avg Orders per Store-Night", yaxis_title="CM / Night Order (₹)")
            st.plotly_chart(style_fig(fig_st, height=340), use_container_width=True)

        st.dataframe(
            c_econ[[
                "city", "night_orders", "store_nights", "orders_per_sn", "avg_gmv",
                "avg_delivery_fee", "var_cm_per_order", "cm_per_order", "total_cm", "breakeven_orders_per_sn",
            ]].round(2),
            use_container_width=True,
            hide_index=True,
        )

    # Free-delivery vs Control unit economics split
    if not night_city_base.empty:
        st.markdown("#### Night Unit Economics: Control (₹25 Fee) vs Free Delivery (₹0 Fee)")
        grp_e = night_city_base.groupby("experiment_group", as_index=False).agg(
            orders=("order_id", "count"),
            avg_gmv=("gmv", "mean"),
            avg_delivery_fee=("delivery_fee", "mean"),
            net_rev_po=("net_revenue", "mean"),
            rider_po=("rider_cost", "mean"),
            pkg_po=("packaging_cost", "mean"),
            store_po=("allocated_night_store_cost", "mean"),
            cm_po=("contribution_margin", "mean"),
        )
        grp_e["var_cm_po"] = grp_e["net_rev_po"] - grp_e["rider_po"] - grp_e["pkg_po"]
        st.dataframe(grp_e.round(2), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# PAGE 4: CUSTOMER ANALYSIS
# ---------------------------------------------------------------------------
elif page == "Customer Analysis":
    page_header(
        "Customer Behavior & Retention Analysis",
        "Descriptive profiles of night vs non-night customers, repeat frequency, and daytime order activity. (Correlation ≠ causation.)",
    )

    cust_f = customers.copy()
    if sel_cities:
        cust_f = cust_f.loc[cust_f["city"].isin(sel_cities)]
    if sel_groups:
        cust_f = cust_f.loc[cust_f["experiment_group"].isin(sel_groups)]

    night_u = cust_f.loc[cust_f["is_night_user"]]
    repeat_u = cust_f.loc[cust_f["is_night_repeat_user"]]
    repeat_rate = 100.0 * len(repeat_u) / len(night_u) if len(night_u) else 0.0

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(kpi_card("Assigned Customers", f"{len(cust_f):,}", "Filtered population"), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Night Customers", f"{len(night_u):,}", f"{100*len(night_u)/max(len(cust_f),1):.1f}% adoption"), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Night Repeat Rate", f"{repeat_rate:.2f}%", f"{len(repeat_u):,} placed 2+ night orders"), unsafe_allow_html=True)
    with c4:
        avg_n = night_u["night_orders"].mean() if len(night_u) else 0.0
        st.markdown(kpi_card("Avg Night Orders", f"{avg_n:.2f}", "Per night customer"), unsafe_allow_html=True)

    st.markdown(
        '<div class="callout-box">'
        '<strong>Correlation vs Causation Note:</strong> Comparing night users with non-night users is <em>descriptive</em>. '
        'Heavier customers are naturally more likely to try night delivery (selection bias). For the causal effect of free delivery, '
        'see the randomized <em>Experiment Analysis</em> page.'
        '</div>',
        unsafe_allow_html=True,
    )

    col_l, col_r = st.columns(2)
    with col_l:
        if not night_u.empty:
            rd = night_u["night_orders"].clip(upper=6).value_counts().sort_index().reset_index()
            rd.columns = ["bucket", "customers"]
            rd["label"] = rd["bucket"].apply(lambda x: "6+" if x == 6 else str(int(x)))
            fig_rd = px.bar(
                rd, x="label", y="customers", text="customers",
                color_discrete_sequence=[PALETTE["night"]],
                title="Distribution of Night Orders Among Night Customers",
            )
            fig_rd.update_traces(texttemplate="%{text:,}", textposition="outside")
            fig_rd.update_layout(xaxis_title="Night Orders Since Launch", yaxis_title="Customers")
            st.plotly_chart(style_fig(fig_rd, height=350), use_container_width=True)

    with col_r:
        seg = cust_f.groupby("is_night_user", as_index=False).agg(
            customers=("customer_id", "count"),
            pre_day=("pre_day_orders", "mean"),
            post_day=("post_day_orders", "mean"),
            post_day_gmv=("post_day_gmv", "mean"),
        )
        seg["Segment"] = seg["is_night_user"].map({True: "Night Users (1+)", False: "Non-Night Users"})
        seg_m = seg.melt(id_vars="Segment", value_vars=["pre_day", "post_day"], var_name="Period", value_name="Avg Day Orders")
        seg_m["Period"] = seg_m["Period"].map({"pre_day": "Pre-Launch (Wk 1–8)", "post_day": "Post-Launch (Wk 9–16)"})
        fig_seg = px.bar(
            seg_m, x="Segment", y="Avg Day Orders", color="Period", barmode="group",
            color_discrete_sequence=[PALETTE["neutral"], PALETTE["day"]],
            text=seg_m["Avg Day Orders"].map(lambda v: f"{v:.2f}"),
            title="Daytime Order Frequency: Night vs Non-Night Customers",
        )
        fig_seg.update_traces(textposition="outside")
        st.plotly_chart(style_fig(fig_seg, height=350), use_container_width=True)

    # Table comparing night vs non-night users
    comp_tbl = cust_f.groupby("is_night_user", as_index=False).agg(
        customers=("customer_id", "count"),
        avg_pre_day_orders=("pre_day_orders", "mean"),
        avg_post_day_orders=("post_day_orders", "mean"),
        avg_pre_day_gmv=("pre_day_gmv", "mean"),
        avg_post_day_gmv=("post_day_gmv", "mean"),
        avg_night_orders=("night_orders", "mean"),
        avg_night_gmv=("night_gmv", "mean"),
        avg_total_post_cm=("total_post_cm", "mean"),
    )
    comp_tbl["segment"] = comp_tbl["is_night_user"].map({True: "Night Users", False: "Non-Night Users"})
    st.dataframe(
        comp_tbl[["segment", "customers", "avg_pre_day_orders", "avg_post_day_orders", "avg_pre_day_gmv", "avg_post_day_gmv", "avg_night_orders", "avg_night_gmv", "avg_total_post_cm"]].round(2),
        use_container_width=True,
        hide_index=True,
    )

    # City-wise repeat rate & night adoption
    city_cust = cust_f.groupby("city", as_index=False).agg(
        assigned=("customer_id", "count"),
        night_users=("is_night_user", "sum"),
        repeat_users=("is_night_repeat_user", "sum"),
    )
    city_cust["adoption_pct"] = 100.0 * city_cust["night_users"] / city_cust["assigned"]
    city_cust["repeat_rate_pct"] = 100.0 * city_cust["repeat_users"] / city_cust["night_users"].clip(lower=1)
    fig_cr = px.bar(
        city_cust, x="city", y=["adoption_pct", "repeat_rate_pct"], barmode="group",
        title="Night Adoption Rate & Repeat Rate by City (%)",
        labels={"value": "Percentage (%)", "variable": "Metric"},
    )
    st.plotly_chart(style_fig(fig_cr, height=330), use_container_width=True)


# ---------------------------------------------------------------------------
# PAGE 5: EXPERIMENT ANALYSIS
# ---------------------------------------------------------------------------
elif page == "Experiment Analysis":
    page_header(
        "A/B Experiment: Free Night Delivery vs Control",
        "Customer-level causal inference across 42,000 randomly assigned users (Week 9–16, 100% fee compliance).",
    )

    rand = experiment["randomization"]
    conv = experiment["conversion"]
    freq = experiment["night_orders_per_user"]
    aov_c = experiment["aov_customer_level"]
    cm_u = experiment["night_cm_per_user"]
    cm_o = experiment["night_cm_per_order"]
    nov = experiment["novelty_effect"]

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.markdown(kpi_card("Night Orders / User", f"+{freq['relative_lift_pct']:.2f}%", f"{freq['treatment_mean']:.4f} vs {freq['control_mean']:.4f}", tone="pos" if freq["significant_005"] else ""), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Conversion Rate", f"+{conv['diff_pp']:.2f} pp", f"{conv['treatment_rate_pct']:.2f}% vs {conv['control_rate_pct']:.2f}%", tone="pos" if conv["significant_005"] else ""), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Customer AOV Diff", f"₹{aov_c['diff']:+,.2f}", f"p = {aov_c['p_value']:.3f}"), unsafe_allow_html=True)
    with c4:
        st.markdown(kpi_card("Night CM / User Diff", f"₹{cm_u['diff']:+,.2f}", f"p = {cm_u['p_value']:.2e}", tone="pos" if cm_u["diff"] >= 0 else "neg"), unsafe_allow_html=True)
    with c5:
        st.markdown(kpi_card("SRM Balance Check", "PASS" if rand["srm_ok"] else "WARN", f"p = {rand['srm_p_value']:.3f}", tone="pos" if rand["srm_ok"] else "neg"), unsafe_allow_html=True)

    st.markdown(
        f'<div class="callout-box {"good" if freq["significant_005"] else ""}">'
        f'<strong>Causal Verdict & Novelty Effect:</strong> Free night delivery significantly raised night orders/user by '
        f'<strong>+{freq["diff"]:.4f}</strong> (95% CI: [{freq["ci_95_low"]:.4f}, {freq["ci_95_high"]:.4f}], p = <strong>{freq["p_value"]:.2e}</strong>, Cohen\'s d = {freq["cohens_d"]:.3f}). '
        f'<strong>Novelty check:</strong> {nov["interpretation"]}'
        f'</div>',
        unsafe_allow_html=True,
    )

    col_l, col_r = st.columns(2)
    with col_l:
        wk_df = pd.DataFrame(nov["weekly"])
        fig_nov = go.Figure()
        fig_nov.add_trace(go.Scatter(
            x=wk_df["post_launch_week"], y=wk_df["free_delivery_orders_per_user"],
            mode="lines+markers", name="Free Delivery (₹0 fee)", line=dict(color=PALETTE["treatment"], width=2.5),
        ))
        fig_nov.add_trace(go.Scatter(
            x=wk_df["post_launch_week"], y=wk_df["control_orders_per_user"],
            mode="lines+markers", name="Control (₹25 fee)", line=dict(color=PALETTE["control"], width=2.5),
        ))
        fig_nov.update_layout(
            title="Weekly Night Orders per Assigned User (Post-Launch Wk 1–8)",
            xaxis=dict(dtick=1, title="Post-Launch Week (Wk 1 = Sep 28)"),
            yaxis_title="Night Orders / Assigned User",
        )
        st.plotly_chart(style_fig(fig_nov, height=350), use_container_width=True)

    with col_r:
        fig_lift = go.Figure()
        fig_lift.add_trace(go.Bar(
            x=wk_df["post_launch_week"], y=wk_df["relative_lift_pct"],
            text=wk_df["relative_lift_pct"].map(lambda v: f"{v:+.1f}%"),
            textposition="outside",
            marker_color=PALETTE["night"],
            name="Relative Lift (%)",
        ))
        fig_lift.add_hline(y=0, line_color="#0F172A")
        fig_lift.update_layout(
            title=f"Weekly Free-Delivery Lift (%) — Slope = {nov['lift_pct_slope_per_week']:+.2f} pp/wk (p={nov['lift_pct_slope_p_value']:.3f})",
            xaxis=dict(dtick=1, title="Post-Launch Week"),
            yaxis_title="Relative Lift vs Control (%)",
        )
        st.plotly_chart(style_fig(fig_lift, height=350), use_container_width=True)

    # Full Statistical Tests Summary Table
    st.markdown("#### Customer-Level Statistical Inference Summary")
    stat_rows = [
        {"Metric": "Night Conversion Rate (%)", "Free Delivery": f"{conv['treatment_rate_pct']:.2f}%", "Control": f"{conv['control_rate_pct']:.2f}%", "Diff (95% CI)": f"{conv['diff_pp']:+.2f} pp [{conv['ci_95_low_pp']:+.2f}, {conv['ci_95_high_pp']:+.2f}]", "Test": "Two-Prop z-test", "p-value": f"{conv['p_value']:.2e}", "Sig (α=0.05)": "Yes" if conv["significant_005"] else "No"},
        {"Metric": "Night Orders / Assigned User", "Free Delivery": f"{freq['treatment_mean']:.4f}", "Control": f"{freq['control_mean']:.4f}", "Diff (95% CI)": f"{freq['diff']:+.4f} [{freq['ci_95_low']:+.4f}, {freq['ci_95_high']:+.4f}]", "Test": "Welch t-test", "p-value": f"{freq['p_value']:.2e}", "Sig (α=0.05)": "Yes" if freq["significant_005"] else "No"},
        {"Metric": "Night Repeat (2+ among converters)", "Free Delivery": f"{experiment['repeat_among_converters']['treatment_rate_pct']:.2f}%", "Control": f"{experiment['repeat_among_converters']['control_rate_pct']:.2f}%", "Diff (95% CI)": f"{experiment['repeat_among_converters']['diff_pp']:+.2f} pp [{experiment['repeat_among_converters']['ci_95_low_pp']:+.2f}, {experiment['repeat_among_converters']['ci_95_high_pp']:+.2f}]", "Test": "Two-Prop z-test", "p-value": f"{experiment['repeat_among_converters']['p_value']:.2e}", "Sig (α=0.05)": "Yes" if experiment["repeat_among_converters"]["significant_005"] else "No"},
        {"Metric": "Customer Mean Night AOV (₹)", "Free Delivery": f"₹{aov_c['treatment_mean']:,.2f}", "Control": f"₹{aov_c['control_mean']:,.2f}", "Diff (95% CI)": f"₹{aov_c['diff']:+,.2f} [{aov_c['ci_95_low']:+.2f}, {aov_c['ci_95_high']:+.2f}]", "Test": "Welch t-test", "p-value": f"{aov_c['p_value']:.4f}", "Sig (α=0.05)": "Yes" if aov_c["significant_005"] else "No"},
        {"Metric": "Night CM / Assigned User (₹)", "Free Delivery": f"₹{cm_u['treatment_mean']:,.2f}", "Control": f"₹{cm_u['control_mean']:,.2f}", "Diff (95% CI)": f"₹{cm_u['diff']:+,.2f} [{cm_u['ci_95_low']:+.2f}, {cm_u['ci_95_high']:+.2f}]", "Test": "Welch t-test", "p-value": f"{cm_u['p_value']:.2e}", "Sig (α=0.05)": "Yes" if cm_u["significant_005"] else "No"},
        {"Metric": "Post-Launch Day Orders DiD", "Free Delivery": f"{experiment['day_spillover']['pre_post_day_orders_did']['treatment_mean']:+.4f}", "Control": f"{experiment['day_spillover']['pre_post_day_orders_did']['control_mean']:+.4f}", "Diff (95% CI)": f"{experiment['day_spillover']['pre_post_day_orders_did']['diff']:+.4f} [{experiment['day_spillover']['pre_post_day_orders_did']['ci_95_low']:+.4f}, {experiment['day_spillover']['pre_post_day_orders_did']['ci_95_high']:+.4f}]", "Test": "Welch t-test (DiD)", "p-value": f"{experiment['day_spillover']['pre_post_day_orders_did']['p_value']:.4f}", "Sig (α=0.05)": "Yes" if experiment["day_spillover"]["pre_post_day_orders_did"]["significant_005"] else "No"},
    ]
    st.dataframe(pd.DataFrame(stat_rows), use_container_width=True, hide_index=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### Randomization & Balance Checks")
        bal_df = pd.DataFrame(rand["city_balance"])
        fig_bal = px.bar(
            bal_df, x="city", y=["free_delivery_pct", "control_pct"], barmode="group",
            title=f"City Balance (χ² p = {rand['city_p_value']:.3f})",
            labels={"value": "Share of Group (%)", "variable": "Group"},
        )
        st.plotly_chart(style_fig(fig_bal, height=320), use_container_width=True)
    with col_b:
        st.markdown("#### Pre-Experiment Covariate Checks")
        pre_tbl = pd.DataFrame([
            {"Check": "Assigned Users", "Free Delivery": f"{rand['assigned_free_delivery']:,}", "Control": f"{rand['assigned_control']:,}", "p-value": f"{rand['srm_p_value']:.4f}"},
            {"Check": "City Distribution (χ²)", "Free Delivery": "Balanced", "Control": "Balanced", "p-value": f"{rand['city_p_value']:.4f}"},
            {"Check": "Mean Signup Tenure (days)", "Free Delivery": f"{rand['signup_tenure_days']['treatment_mean']:.1f}", "Control": f"{rand['signup_tenure_days']['control_mean']:.1f}", "p-value": f"{rand['signup_tenure_days']['p_value']:.4f}"},
            {"Check": "Pre-Launch Day Orders/User", "Free Delivery": f"{rand['pre_launch_day_orders']['treatment_mean']:.3f}", "Control": f"{rand['pre_launch_day_orders']['control_mean']:.3f}", "p-value": f"{rand['pre_launch_day_orders']['p_value']:.4f}"},
            {"Check": "Pre-Launch Day GMV/User (₹)", "Free Delivery": f"₹{rand['pre_launch_day_gmv']['treatment_mean']:,.1f}", "Control": f"₹{rand['pre_launch_day_gmv']['control_mean']:,.1f}", "p-value": f"{rand['pre_launch_day_gmv']['p_value']:.4f}"},
        ])
        st.dataframe(pre_tbl, use_container_width=True, hide_index=True)

    st.markdown("#### Heterogeneous Treatment Effects by City")
    st.dataframe(pd.DataFrame(experiment["city_hte"]).round(4), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# PAGE 6: DEMAND FORECAST
# ---------------------------------------------------------------------------
elif page == "Demand Forecast":
    page_header(
        "Four-Week Night Demand Forecast (28 Days)",
        f"Chronologically validated daily forecast using {fc_metrics['best_model']} (no data leakage; last 14 days holdout).",
    )

    bm = fc_metrics["best_model_metrics"]
    bl = fc_metrics["baseline_metrics"]
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.markdown(kpi_card("Winning Model", fc_metrics["best_model"].split("(")[0].strip(), "Best holdout RMSE"), unsafe_allow_html=True)
    with c2:
        st.markdown(kpi_card("Holdout RMSE", f"{bm['rmse']:.2f}", f"Baseline: {bl['rmse']:.2f}", tone="pos" if bm["rmse"] <= bl["rmse"] else ""), unsafe_allow_html=True)
    with c3:
        st.markdown(kpi_card("Holdout MAE", f"{bm['mae']:.2f}", f"MAPE: {bm['mape_pct']:.2f}%"), unsafe_allow_html=True)
    with c4:
        st.markdown(kpi_card("Next 28d Total", f"{fc_metrics['predicted_total_28d_orders']:,.0f}", f"Avg {fc_metrics['predicted_daily_avg_orders']:.1f}/night"), unsafe_allow_html=True)
    with c5:
        st.markdown(kpi_card("Weekend Uplift", f"{fc_metrics['weekend_uplift_pct']:+.1f}%", f"{fc_metrics['weekend_avg_orders']:.1f} vs {fc_metrics['weekday_avg_orders']:.1f}"), unsafe_allow_html=True)

    fig_fc = go.Figure()
    hist_dates = pd.to_datetime(hist_daily["date"])
    fc_dates = pd.to_datetime(fc_28d["date"])

    fig_fc.add_trace(go.Scatter(
        x=hist_dates, y=hist_daily["actual_night_orders"],
        mode="lines+markers", name="Actual Night Orders", line=dict(color="#0F172A", width=2),
    ))
    holdout = hist_daily.dropna(subset=["holdout_pred_best"])
    fig_fc.add_trace(go.Scatter(
        x=pd.to_datetime(holdout["date"]), y=holdout["holdout_pred_best"],
        mode="lines+markers", name="Holdout Prediction (Best)", line=dict(color=PALETTE["warning"], width=2, dash="dash"),
    ))
    fig_fc.add_trace(go.Scatter(
        x=pd.concat([fc_dates, fc_dates[::-1]]),
        y=pd.concat([fc_28d["upper_95"], fc_28d["lower_95"][::-1]]),
        fill="toself", fillcolor="rgba(79, 70, 229, 0.16)", line=dict(color="rgba(255,255,255,0)"),
        name="95% Prediction Interval",
    ))
    fig_fc.add_trace(go.Scatter(
        x=fc_dates, y=fc_28d["predicted_night_orders"],
        mode="lines+markers", name="28-Day Forecast", line=dict(color=PALETTE["night"], width=2.5),
    ))
    fig_fc.update_layout(
        title="Historical Night Orders, Holdout Validation & Next 28-Day Forecast",
        xaxis_title="Date", yaxis_title="Daily Night Orders",
    )
    st.plotly_chart(style_fig(fig_fc, height=410), use_container_width=True)

    col_l, col_r = st.columns(2)
    with col_l:
        dow_df = pd.DataFrame(fc_metrics["dow_seasonality"])
        fig_dow = px.bar(
            dow_df, x="day_name", y="mean_orders", color="is_weekend",
            color_discrete_map={False: PALETTE["day"], True: PALETTE["night"]},
            text=dow_df["mean_orders"].map(lambda v: f"{v:.1f}"),
            title="Day-of-Week Seasonality (Avg Night Orders)",
        )
        fig_dow.update_traces(textposition="outside")
        fig_dow.update_layout(xaxis_title="", yaxis_title="Avg Night Orders", showlegend=False)
        st.plotly_chart(style_fig(fig_dow, height=330), use_container_width=True)

    with col_r:
        comp_df = pd.DataFrame(fc_metrics["model_comparison"]).sort_values("rmse")
        st.markdown("#### Holdout Model Comparison (Last 14 Days)")
        st.dataframe(comp_df.round(2), use_container_width=True, hide_index=True)
        st.markdown("#### Projected 28-Day City Demand Allocation")
        st.dataframe(pd.DataFrame(fc_metrics["city_share_forecast_28d"]), use_container_width=True, hide_index=True)

    with st.expander("View Full 28-Day Daily Forecast Table"):
        st.dataframe(fc_28d, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# PAGE 7: ASK THE DATA (AI-ASSISTED SAFE Q&A)
# ---------------------------------------------------------------------------
elif page == "Ask the Data":
    page_header(
        "Ask the Data (Safe Analytical Assistant)",
        "Query verified DuckDB metrics using natural language. Zero arbitrary SQL execution — routed to audited read-only queries.",
    )

    st.caption(
        "Engine status: "
        + ("LLM API detected + safe DuckDB query layer" if is_llm_configured() else "Deterministic safe DuckDB query router active (no API key required)")
    )

    presets = [
        "Which city is losing the most money at night?",
        "What is the night repeat rate?",
        "Does free delivery improve night order frequency?",
        "Which hour has the lowest contribution margin?",
        "What is the refund rate for night vs day?",
        "What is the on-time delivery percentage?",
        "What is the next 28-day night demand forecast?",
    ]
    col_p = st.columns(4)
    chosen_preset = None
    for idx, q in enumerate(presets[:4]):
        if col_p[idx].button(q, use_container_width=True):
            chosen_preset = q

    user_q = st.text_input("Or ask your own question:", value=chosen_preset or presets[0])
    if st.button("Analyze", type="primary") or chosen_preset:
        res = answer_question(user_q)
        st.markdown(f'<div class="callout-box good"><strong>{res["title"]}</strong><br>{res["answer_text"]}</div>', unsafe_allow_html=True)
        st.dataframe(res["table"], use_container_width=True, hide_index=True)
        st.caption(f"Verified source: `{res['sql_source']}` | Mode: {res['mode']}")


# ---------------------------------------------------------------------------
# PAGE 8: ALL 12 BUSINESS QUESTIONS
# ---------------------------------------------------------------------------
elif page == "12 Business Questions":
    page_header(
        "Answers to All 12 Business Questions",
        "Every answer is computed directly via reproducible DuckDB SQL queries in sql/ on cleaned data.",
    )
    st.dataframe(answers_12, use_container_width=True, hide_index=True, height=520)
    st.download_button(
        "Download 12 Answers CSV",
        data=answers_12.to_csv(index=False).encode("utf-8"),
        file_name="zippto_12_business_questions.csv",
        mime="text/csv",
    )
