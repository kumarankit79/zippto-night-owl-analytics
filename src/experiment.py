"""A/B experiment evaluation for Zippto Night Owl free-delivery vs control.

Uses customer-level observations (all 42,000 assigned users) for valid statistical inference.
Includes:
- Randomization / balance checks (sample size, city distribution, signup tenure, pre-launch orders & GMV)
- Conversion rate (1+ night orders) with two-proportion z-test & Wilson 95% CIs
- Order frequency (night orders per assigned user) with Welch t-test, Mann-Whitney U, Cohen's d, bootstrap 95% CI
- AOV comparison (both customer-level average order value and order-level descriptive comparison)
- Contribution margin per order and per assigned user (with Welch t-test & 95% CI)
- Week-by-week novelty effect analysis (Weeks 9–16 / Post-launch Weeks 1–8) + OLS trend test on lift
- Causal check on daytime cannibalization / halo (pre-post day orders diff-in-diff across assigned groups)
"""

from __future__ import annotations

import json
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm

from src.config import DATA_PROCESSED_DIR, OUTPUTS_DIR


def _welch_ci(x_treat: np.ndarray, x_ctrl: np.ndarray, alpha: float = 0.05) -> dict:
    """Welch's two-sample t-test with exact difference-in-means 95% CI and Cohen's d."""
    m1, m0 = float(np.mean(x_treat)), float(np.mean(x_ctrl))
    v1, v0 = float(np.var(x_treat, ddof=1)), float(np.var(x_ctrl, ddof=1))
    n1, n0 = len(x_treat), len(x_ctrl)
    diff = m1 - m0
    se = float(np.sqrt(v1 / n1 + v0 / n0))
    # Welch-Satterthwaite degrees of freedom
    df_ws = (v1 / n1 + v0 / n0) ** 2 / (((v1 / n1) ** 2) / (n1 - 1) + ((v0 / n0) ** 2) / (n0 - 1))
    t_crit = float(stats.t.ppf(1 - alpha / 2, df_ws))
    t_stat = diff / se if se > 0 else 0.0
    p_val = float(2 * (1 - stats.t.cdf(abs(t_stat), df_ws)))
    # Pooled SD for Cohen's d
    pooled_sd = float(np.sqrt(((n1 - 1) * v1 + (n0 - 1) * v0) / (n1 + n0 - 2)))
    cohens_d = diff / pooled_sd if pooled_sd > 0 else 0.0
    rel_lift_pct = (diff / m0 * 100.0) if m0 != 0 else np.nan
    return {
        "treatment_mean": m1,
        "control_mean": m0,
        "diff": diff,
        "relative_lift_pct": float(rel_lift_pct),
        "se": se,
        "ci_95_low": diff - t_crit * se,
        "ci_95_high": diff + t_crit * se,
        "t_stat": float(t_stat),
        "df": float(df_ws),
        "p_value": p_val,
        "cohens_d": float(cohens_d),
        "significant_005": bool(p_val < 0.05),
    }


def _two_prop_ztest(k1: int, n1: int, k0: int, n0: int) -> dict:
    p1 = k1 / n1
    p0 = k0 / n0
    diff = p1 - p0
    p_pool = (k1 + k0) / (n1 + n0)
    se_pool = float(np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n0)))
    z_stat = diff / se_pool if se_pool > 0 else 0.0
    p_val = float(2 * (1 - stats.norm.cdf(abs(z_stat))))
    se_wald = float(np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0))
    return {
        "treatment_count": int(k1),
        "treatment_n": int(n1),
        "treatment_rate_pct": float(100.0 * p1),
        "control_count": int(k0),
        "control_n": int(n0),
        "control_rate_pct": float(100.0 * p0),
        "diff_pp": float(100.0 * diff),
        "relative_lift_pct": float(100.0 * (p1 / p0 - 1.0)) if p0 > 0 else np.nan,
        "ci_95_low_pp": float(100.0 * (diff - 1.95996 * se_wald)),
        "ci_95_high_pp": float(100.0 * (diff + 1.95996 * se_wald)),
        "z_stat": float(z_stat),
        "p_value": p_val,
        "significant_005": bool(p_val < 0.05),
    }


def _bootstrap_mean_diff_ci(x_treat: np.ndarray, x_ctrl: np.ndarray, n_boot: int = 2000, seed: int = 42) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    n1, n0 = len(x_treat), len(x_ctrl)
    # Vectorized chunked bootstrap for speed and low memory
    diffs = np.empty(n_boot, dtype=np.float64)
    for i in range(n_boot):
        s1 = rng.choice(x_treat, size=n1, replace=True).mean()
        s0 = rng.choice(x_ctrl, size=n0, replace=True).mean()
        diffs[i] = s1 - s0
    return float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))


def run_experiment_analysis(save_outputs: bool = True) -> dict:
    """Execute complete customer-level A/B experiment evaluation."""
    cust = pd.read_parquet(DATA_PROCESSED_DIR / "customers_enriched.parquet")
    df = pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")
    night = df.loc[df["since_launch"] & df["is_night"]].copy()

    treat = cust.loc[cust["experiment_group"] == "free_delivery"].copy()
    ctrl = cust.loc[cust["experiment_group"] == "control"].copy()
    n_t, n_c = len(treat), len(ctrl)

    # A. Randomization / Balance Checks
    # Sample ratio mismatch (SRM) chi-square test against 50/50 split
    srm_stat, srm_p = stats.chisquare([n_t, n_c], f_exp=[(n_t + n_c) / 2, (n_t + n_c) / 2])
    city_ct = pd.crosstab(cust["city"], cust["experiment_group"])
    city_chi2, city_p, city_dof, _ = stats.chi2_contingency(city_ct)
    city_balance = [
        {
            "city": city,
            "free_delivery": int(city_ct.loc[city, "free_delivery"]),
            "control": int(city_ct.loc[city, "control"]),
            "free_delivery_pct": float(100.0 * city_ct.loc[city, "free_delivery"] / n_t),
            "control_pct": float(100.0 * city_ct.loc[city, "control"] / n_c),
        }
        for city in city_ct.index
    ]

    tenure_test = _welch_ci(treat["tenure_days_at_launch"].values, ctrl["tenure_days_at_launch"].values)
    ks_tenure_stat, ks_tenure_p = stats.ks_2samp(
        treat["tenure_days_at_launch"].values, ctrl["tenure_days_at_launch"].values
    )
    pre_orders_test = _welch_ci(treat["pre_day_orders"].values, ctrl["pre_day_orders"].values)
    pre_gmv_test = _welch_ci(treat["pre_day_gmv"].values, ctrl["pre_day_gmv"].values)

    randomization = {
        "assigned_free_delivery": int(n_t),
        "assigned_control": int(n_c),
        "share_free_delivery_pct": float(100.0 * n_t / (n_t + n_c)),
        "srm_chi2": float(srm_stat),
        "srm_p_value": float(srm_p),
        "srm_ok": bool(srm_p >= 0.01),
        "city_chi2": float(city_chi2),
        "city_p_value": float(city_p),
        "city_dof": int(city_dof),
        "city_balance": city_balance,
        "signup_tenure_days": tenure_test,
        "signup_tenure_ks_stat": float(ks_tenure_stat),
        "signup_tenure_ks_p": float(ks_tenure_p),
        "pre_launch_day_orders": pre_orders_test,
        "pre_launch_day_gmv": pre_gmv_test,
    }

    # B. Customer Conversion (1+ night order)
    conv_test = _two_prop_ztest(
        int(treat["is_night_user"].sum()), n_t,
        int(ctrl["is_night_user"].sum()), n_c,
    )

    # Repeat conversion among all assigned users (2+ night orders) and among converters
    repeat_assigned_test = _two_prop_ztest(
        int(treat["is_night_repeat_user"].sum()), n_t,
        int(ctrl["is_night_repeat_user"].sum()), n_c,
    )
    t_conv = treat.loc[treat["is_night_user"]]
    c_conv = ctrl.loc[ctrl["is_night_user"]]
    repeat_among_converters_test = _two_prop_ztest(
        int(t_conv["is_night_repeat_user"].sum()), len(t_conv),
        int(c_conv["is_night_repeat_user"].sum()), len(c_conv),
    )

    # C. Night Order Frequency per assigned user
    freq_test = _welch_ci(treat["night_orders"].values, ctrl["night_orders"].values)
    mw_u, mw_p = stats.mannwhitneyu(treat["night_orders"].values, ctrl["night_orders"].values, alternative="two-sided")
    boot_lo, boot_hi = _bootstrap_mean_diff_ci(treat["night_orders"].values, ctrl["night_orders"].values, n_boot=2000)
    freq_test["mann_whitney_u"] = float(mw_u)
    freq_test["mann_whitney_p"] = float(mw_p)
    freq_test["bootstrap_95_low"] = boot_lo
    freq_test["bootstrap_95_high"] = boot_hi

    # D. Average Order Value (customer-level mean AOV among night converters + order-level summary)
    t_cust_aov = (t_conv["night_gmv"] / t_conv["night_orders"]).values
    c_cust_aov = (c_conv["night_gmv"] / c_conv["night_orders"]).values
    aov_customer_level = _welch_ci(t_cust_aov, c_cust_aov)

    night_t = night.loc[night["experiment_group"] == "free_delivery"]
    night_c = night.loc[night["experiment_group"] == "control"]
    aov_order_level = {
        "free_delivery_mean": float(night_t["gmv"].mean()),
        "control_mean": float(night_c["gmv"].mean()),
        "diff": float(night_t["gmv"].mean() - night_c["gmv"].mean()),
    }

    # E. Contribution Margin
    cm_per_user_night = _welch_ci(treat["night_cm"].values, ctrl["night_cm"].values)
    cm_per_user_total = _welch_ci(treat["total_post_cm"].values, ctrl["total_post_cm"].values)
    cm_per_order_night = {
        "free_delivery_orders": int(len(night_t)),
        "control_orders": int(len(night_c)),
        "free_delivery_cm_per_order": float(night_t["contribution_margin"].mean()),
        "control_cm_per_order": float(night_c["contribution_margin"].mean()),
        "diff_per_order": float(night_t["contribution_margin"].mean() - night_c["contribution_margin"].mean()),
        "free_delivery_var_cm_per_order": float((night_t["net_revenue"] - night_t["rider_cost"] - night_t["packaging_cost"]).mean()),
        "control_var_cm_per_order": float((night_c["net_revenue"] - night_c["rider_cost"] - night_c["packaging_cost"]).mean()),
        "free_delivery_delivery_fee_avg": float(night_t["delivery_fee"].mean()),
        "control_delivery_fee_avg": float(night_c["delivery_fee"].mean()),
    }

    # Daytime spillover / halo / cannibalization check (causal!)
    post_day_orders_test = _welch_ci(treat["post_day_orders"].values, ctrl["post_day_orders"].values)
    day_did_test = _welch_ci(treat["day_order_change"].values, ctrl["day_order_change"].values)
    post_day_gmv_test = _welch_ci(treat["post_day_gmv"].values, ctrl["post_day_gmv"].values)

    # F. Week-by-Week Novelty Effect Analysis (Weeks 9 to 16)
    weekly_rows = []
    for wk in sorted(night["week_number"].unique()):
        wk_df = night.loc[night["week_number"] == wk]
        t_cnt = wk_df.loc[wk_df["experiment_group"] == "free_delivery"].groupby("customer_id").size()
        c_cnt = wk_df.loc[wk_df["experiment_group"] == "control"].groupby("customer_id").size()

        t_vec = treat["customer_id"].map(t_cnt).fillna(0).values
        c_vec = ctrl["customer_id"].map(c_cnt).fillna(0).values
        wt = _welch_ci(t_vec, c_vec)

        t_conv_wk = int((t_vec >= 1).sum())
        c_conv_wk = int((c_vec >= 1).sum())
        wk_conv = _two_prop_ztest(t_conv_wk, n_t, c_conv_wk, n_c)

        wk_start = wk_df["week_start_ist"].iloc[0]
        weekly_rows.append({
            "week_number": int(wk),
            "post_launch_week": int(wk - 8),
            "week_start_ist": wk_start,
            "free_delivery_orders": int(t_vec.sum()),
            "control_orders": int(c_vec.sum()),
            "free_delivery_orders_per_user": wt["treatment_mean"],
            "control_orders_per_user": wt["control_mean"],
            "abs_diff_orders_per_user": wt["diff"],
            "ci_95_low": wt["ci_95_low"],
            "ci_95_high": wt["ci_95_high"],
            "relative_lift_pct": wt["relative_lift_pct"],
            "p_value": wt["p_value"],
            "significant_005": wt["significant_005"],
            "fd_conv_pct": wk_conv["treatment_rate_pct"],
            "ctrl_conv_pct": wk_conv["control_rate_pct"],
        })
    weekly_df = pd.DataFrame(weekly_rows)

    # Trend test on weekly relative lift (%) over post-launch weeks 1..8
    X = sm.add_constant(weekly_df["post_launch_week"].values)
    ols_lift = sm.OLS(weekly_df["relative_lift_pct"].values, X).fit()
    ols_abs = sm.OLS(weekly_df["abs_diff_orders_per_user"].values, X).fit()

    novelty = {
        "weekly": weekly_rows,
        "lift_pct_slope_per_week": float(ols_lift.params[1]),
        "lift_pct_slope_p_value": float(ols_lift.pvalues[1]),
        "lift_pct_r_squared": float(ols_lift.rsquared),
        "abs_diff_slope_per_week": float(ols_abs.params[1]),
        "abs_diff_slope_p_value": float(ols_abs.pvalues[1]),
        "interpretation": _interpret_novelty(float(ols_lift.params[1]), float(ols_lift.pvalues[1]), weekly_df),
    }

    # City-level heterogeneous treatment effects
    city_hte = []
    for city in sorted(cust["city"].unique()):
        ct_sub = treat.loc[treat["city"] == city]
        cc_sub = ctrl.loc[ctrl["city"] == city]
        wt_c = _welch_ci(ct_sub["night_orders"].values, cc_sub["night_orders"].values)
        cm_c = _welch_ci(ct_sub["night_cm"].values, cc_sub["night_cm"].values)
        city_hte.append({
            "city": city,
            "free_delivery_n": int(len(ct_sub)),
            "control_n": int(len(cc_sub)),
            "fd_orders_per_user": wt_c["treatment_mean"],
            "ctrl_orders_per_user": wt_c["control_mean"],
            "lift_pct": wt_c["relative_lift_pct"],
            "p_value": wt_c["p_value"],
            "cm_per_user_diff": cm_c["diff"],
            "cm_per_user_p": cm_c["p_value"],
        })

    results = {
        "randomization": randomization,
        "conversion": conv_test,
        "repeat_among_assigned": repeat_assigned_test,
        "repeat_among_converters": repeat_among_converters_test,
        "night_orders_per_user": freq_test,
        "aov_customer_level": aov_customer_level,
        "aov_order_level": aov_order_level,
        "night_cm_per_user": cm_per_user_night,
        "total_post_cm_per_user": cm_per_user_total,
        "night_cm_per_order": cm_per_order_night,
        "day_spillover": {
            "post_day_orders_per_user": post_day_orders_test,
            "pre_post_day_orders_did": day_did_test,
            "post_day_gmv_per_user": post_day_gmv_test,
        },
        "novelty_effect": novelty,
        "city_hte": city_hte,
    }

    if save_outputs:
        with open(OUTPUTS_DIR / "experiment_results.json", "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)
        weekly_df.to_csv(OUTPUTS_DIR / "experiment_weekly_novelty.csv", index=False)
        pd.DataFrame(city_hte).to_csv(OUTPUTS_DIR / "experiment_city_hte.csv", index=False)

    return results


def _interpret_novelty(slope: float, p_val: float, weekly_df: pd.DataFrame) -> str:
    w1_lift = float(weekly_df.iloc[0]["relative_lift_pct"])
    w8_lift = float(weekly_df.iloc[-1]["relative_lift_pct"])
    w1_s = f"{w1_lift:+.1f}%" if abs(w1_lift) >= 0.05 else "0.0%"
    w8_s = f"{w8_lift:+.1f}%" if abs(w8_lift) >= 0.05 else "0.0%"
    if p_val < 0.05 and slope < 0:
        return (
            f"Declining (novelty effect detected): relative lift fell from {w1_s} in post-launch Week 1 "
            f"to {w8_s} in Week 8 (slope = {slope:.2f} pp/week, p = {p_val:.4f})."
        )
    if p_val < 0.05 and slope > 0:
        return (
            f"Increasing: relative lift grew from {w1_s} in post-launch Week 1 "
            f"to {w8_s} in Week 8 (slope = +{slope:.2f} pp/week, p = {p_val:.4f})."
        )
    return (
        f"Stable (no statistically significant novelty decay): lift moved from {w1_s} (Week 1) "
        f"to {w8_s} (Week 8), slope = {slope:+.2f} pp/week (p = {p_val:.4f})."
    )


if __name__ == "__main__":
    res = run_experiment_analysis(save_outputs=True)
    print("Orders/user lift:", round(res["night_orders_per_user"]["relative_lift_pct"], 2), "%")
    print("p-value:", res["night_orders_per_user"]["p_value"])
    print("Novelty:", res["novelty_effect"]["interpretation"])
