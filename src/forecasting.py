"""Four-week (28-day) daily night-order demand forecasting with chronological validation.

Avoids data leakage by evaluating strictly on a chronological holdout window
(last 14 days: 2026-11-09 to 2026-11-22) after training only on the first 42 days
(2026-09-28 to 2026-11-08).

Models compared:
1. Baseline 1: Seasonal Naive (same weekday from prior week)
2. Baseline 2: 7-day rolling mean
3. Model A: Holt-Winters Exponential Smoothing (additive trend + weekly seasonality, damped)
4. Model B: Linear Regression with day-of-week dummies + time trend
5. Model C: SARIMAX(1,0,0)(1,0,0,7) with linear trend

Selects the best model by holdout RMSE (ties broken by MAE), refits on all 56 observed nights,
and produces a 28-day forecast (2026-11-23 to 2026-12-20) with 95% prediction intervals.
"""

from __future__ import annotations

import json
import warnings
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from src.config import DATA_PROCESSED_DIR, OUTPUTS_DIR

warnings.filterwarnings("ignore")


def _mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.mean(np.abs((y_true - y_pred) / np.maximum(y_true, 1.0))) * 100.0)


def _metrics(y_true, y_pred) -> dict:
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mape_pct": _mape(y_true, y_pred),
    }


def _build_calendar_features(dates: pd.DatetimeIndex, origin: pd.Timestamp) -> pd.DataFrame:
    t = (dates - origin).days.astype(float)
    dow = dates.dayofweek
    X = pd.DataFrame({"t": t}, index=dates)
    for d in range(1, 7):  # Monday=0 reference
        X[f"dow_{d}"] = (dow == d).astype(float)
    return X


def run_demand_forecast(holdout_days: int = 14, horizon_days: int = 28, save_outputs: bool = True) -> dict:
    """Aggregate night orders by date, validate models chronologically, and forecast next 28 days."""
    df = pd.read_parquet(DATA_PROCESSED_DIR / "orders_delivered.parquet")
    night = df.loc[df["since_launch"] & df["is_night"]].copy()

    # Daily night order count across complete 56-day post-launch calendar
    full_idx = pd.date_range("2026-09-28", "2026-11-22", freq="D")
    daily = (
        night.groupby("order_date_ist")["order_id"]
        .count()
        .reindex(full_idx.strftime("%Y-%m-%d"), fill_value=0)
    )
    ts = pd.Series(daily.values.astype(float), index=full_idx, name="night_orders")

    # Seasonality summary (weekday vs weekend)
    seasonality_df = pd.DataFrame({"date": ts.index, "night_orders": ts.values})
    seasonality_df["dow"] = seasonality_df["date"].dt.dayofweek
    seasonality_df["day_name"] = seasonality_df["date"].dt.day_name()
    seasonality_df["is_weekend"] = seasonality_df["dow"].isin([5, 6])
    dow_summary = (
        seasonality_df.groupby(["dow", "day_name", "is_weekend"], as_index=False)
        .agg(mean_orders=("night_orders", "mean"), std_orders=("night_orders", "std"), days=("night_orders", "count"))
        .sort_values("dow")
    )
    weekday_mean = float(seasonality_df.loc[~seasonality_df["is_weekend"], "night_orders"].mean())
    weekend_mean = float(seasonality_df.loc[seasonality_df["is_weekend"], "night_orders"].mean())

    # Chronological train/holdout split
    train = ts.iloc[:-holdout_days]
    test = ts.iloc[-holdout_days:]
    origin = train.index[0]

    preds_holdout: dict[str, np.ndarray] = {}

    # Baseline 1: Seasonal Naive (last week's same weekday repeated)
    last_week = train.iloc[-7:].values
    preds_holdout["Seasonal Naive (7-day lag)"] = np.tile(last_week, int(np.ceil(holdout_days / 7)))[:holdout_days]

    # Baseline 2: 7-day rolling mean
    preds_holdout["7-Day Mean Baseline"] = np.full(holdout_days, train.iloc[-7:].mean())

    # Model A: Holt-Winters Exponential Smoothing (damped additive trend + additive weekly seasonality)
    hw_fit = ExponentialSmoothing(
        train,
        trend="add",
        damped_trend=True,
        seasonal="add",
        seasonal_periods=7,
        initialization_method="estimated",
    ).fit(optimized=True)
    preds_holdout["Holt-Winters (Damped Additive)"] = hw_fit.forecast(holdout_days).values

    # Model B: Ridge Regression (trend + day-of-week seasonality)
    X_train = _build_calendar_features(train.index, origin)
    X_test = _build_calendar_features(test.index, origin)
    ridge = Ridge(alpha=1.0)
    ridge.fit(X_train, train.values)
    preds_holdout["Trend + DOW Regression (Ridge)"] = ridge.predict(X_test)

    # Model C: SARIMAX(1,0,0)(1,0,0,7) with trend
    try:
        sarimax_fit = SARIMAX(
            train,
            order=(1, 0, 0),
            seasonal_order=(1, 0, 0, 7),
            trend="ct",
            enforce_stationarity=False,
            enforce_invertibility=False,
        ).fit(disp=False)
        preds_holdout["SARIMAX(1,0,0)(1,0,0,7)"] = sarimax_fit.get_forecast(steps=holdout_days).predicted_mean.values
    except Exception:
        pass

    # Evaluate all models on chronological holdout
    eval_rows = []
    for name, yhat in preds_holdout.items():
        m = _metrics(test.values, yhat)
        eval_rows.append({"model": name, **m})
    eval_df = pd.DataFrame(eval_rows).sort_values(["rmse", "mae"]).reset_index(drop=True)
    best_model = str(eval_df.iloc[0]["model"])

    # Refit best model on all 56 observed nights and forecast next 28 days
    future_idx = pd.date_range(ts.index[-1] + pd.Timedelta(days=1), periods=horizon_days, freq="D")
    holdout_resid_std = float(np.std(test.values - preds_holdout[best_model], ddof=1))

    if best_model == "Holt-Winters (Damped Additive)":
        full_fit = ExponentialSmoothing(
            ts,
            trend="add",
            damped_trend=True,
            seasonal="add",
            seasonal_periods=7,
            initialization_method="estimated",
        ).fit(optimized=True)
        forecast_vals = full_fit.forecast(horizon_days).values
        # Simulation-based or analytical expanding interval from residual std
        h_steps = np.arange(1, horizon_days + 1)
        resid_std = float(np.std(full_fit.resid, ddof=1))
        se_vec = np.maximum(resid_std, holdout_resid_std) * np.sqrt(1.0 + 0.015 * (h_steps - 1))
        lower_95 = forecast_vals - 1.95996 * se_vec
        upper_95 = forecast_vals + 1.95996 * se_vec
    elif best_model == "Trend + DOW Regression (Ridge)":
        X_full = _build_calendar_features(ts.index, origin)
        X_fut = _build_calendar_features(future_idx, origin)
        full_ridge = Ridge(alpha=1.0).fit(X_full, ts.values)
        forecast_vals = full_ridge.predict(X_fut)
        resid_std = float(np.std(ts.values - full_ridge.predict(X_full), ddof=X_full.shape[1] + 1))
        h_steps = np.arange(1, horizon_days + 1)
        se_vec = np.maximum(resid_std, holdout_resid_std) * np.sqrt(1.0 + 0.02 * (h_steps - 1))
        lower_95 = forecast_vals - 1.95996 * se_vec
        upper_95 = forecast_vals + 1.95996 * se_vec
    elif best_model == "SARIMAX(1,0,0)(1,0,0,7)":
        full_sx = SARIMAX(
            ts,
            order=(1, 0, 0),
            seasonal_order=(1, 0, 0, 7),
            trend="ct",
            enforce_stationarity=False,
            enforce_invertibility=False,
        ).fit(disp=False)
        fc = full_sx.get_forecast(steps=horizon_days)
        forecast_vals = fc.predicted_mean.values
        ci = fc.conf_int(alpha=0.05)
        lower_95 = ci.iloc[:, 0].values
        upper_95 = ci.iloc[:, 1].values
    else:
        last_w = ts.iloc[-7:].values
        forecast_vals = np.tile(last_w, int(np.ceil(horizon_days / 7)))[:horizon_days]
        se_vec = np.full(horizon_days, holdout_resid_std)
        lower_95 = forecast_vals - 1.95996 * se_vec
        upper_95 = forecast_vals + 1.95996 * se_vec

    # Also build combined historical + holdout prediction + 28d forecast frame
    hist_df = pd.DataFrame({
        "date": ts.index.strftime("%Y-%m-%d"),
        "actual_night_orders": ts.values.astype(int),
        "split": ["Train"] * (len(ts) - holdout_days) + ["Holdout"] * holdout_days,
        "holdout_pred_best": [np.nan] * (len(ts) - holdout_days) + np.round(preds_holdout[best_model], 1).tolist(),
        "holdout_pred_baseline": [np.nan] * (len(ts) - holdout_days) + np.round(preds_holdout["Seasonal Naive (7-day lag)"], 1).tolist(),
    })

    forecast_df = pd.DataFrame({
        "date": future_idx.strftime("%Y-%m-%d"),
        "day_name": future_idx.day_name(),
        "is_weekend": future_idx.dayofweek.isin([5, 6]),
        "predicted_night_orders": np.round(np.maximum(forecast_vals, 0), 1),
        "lower_95": np.round(np.maximum(lower_95, 0), 1),
        "upper_95": np.round(np.maximum(upper_95, 0), 1),
        "model": best_model,
    })

    # City-share forecast allocation (descriptive proportional estimate using last 4 weeks share)
    recent_night = night.loc[night["week_number"] >= 13]
    city_shares = (recent_night["city"].value_counts() / len(recent_night)).to_dict()
    total_28d_pred = float(forecast_df["predicted_night_orders"].sum())
    city_forecast = [
        {"city": c, "recent_share_pct": float(sh * 100), "predicted_28d_orders": round(total_28d_pred * sh, 0)}
        for c, sh in sorted(city_shares.items(), key=lambda kv: -kv[1])
    ]

    # Simple linear trend check over the 56 observed days
    x_idx = np.arange(len(ts), dtype=float)
    slope, intercept = np.polyfit(x_idx, ts.values, 1)

    metrics_out = {
        "train_start": train.index[0].strftime("%Y-%m-%d"),
        "train_end": train.index[-1].strftime("%Y-%m-%d"),
        "train_days": int(len(train)),
        "holdout_start": test.index[0].strftime("%Y-%m-%d"),
        "holdout_end": test.index[-1].strftime("%Y-%m-%d"),
        "holdout_days": int(holdout_days),
        "forecast_start": future_idx[0].strftime("%Y-%m-%d"),
        "forecast_end": future_idx[-1].strftime("%Y-%m-%d"),
        "forecast_horizon_days": int(horizon_days),
        "best_model": best_model,
        "model_comparison": eval_rows,
        "best_model_metrics": eval_df.iloc[0].to_dict(),
        "baseline_metrics": eval_df.loc[eval_df["model"] == "Seasonal Naive (7-day lag)"].iloc[0].to_dict(),
        "weekday_avg_orders": round(weekday_mean, 2),
        "weekend_avg_orders": round(weekend_mean, 2),
        "weekend_uplift_pct": round((weekend_mean / weekday_mean - 1.0) * 100.0, 2),
        "observed_daily_trend_slope_orders_per_day": round(float(slope), 3),
        "observed_total_56d_orders": int(ts.sum()),
        "predicted_total_28d_orders": round(total_28d_pred, 0),
        "predicted_daily_avg_orders": round(total_28d_pred / horizon_days, 1),
        "city_share_forecast_28d": city_forecast,
        "dow_seasonality": dow_summary.round(2).to_dict(orient="records"),
    }

    if save_outputs:
        hist_df.to_csv(DATA_PROCESSED_DIR / "night_daily_history.csv", index=False)
        forecast_df.to_csv(DATA_PROCESSED_DIR / "forecast_28d.csv", index=False)
        forecast_df.to_csv(OUTPUTS_DIR / "forecast_next_28_days.csv", index=False)
        eval_df.to_csv(OUTPUTS_DIR / "forecast_model_comparison.csv", index=False)
        with open(OUTPUTS_DIR / "forecast_metrics.json", "w", encoding="utf-8") as f:
            json.dump(metrics_out, f, indent=2)

    return metrics_out


if __name__ == "__main__":
    m = run_demand_forecast(save_outputs=True)
    print("Best model:", m["best_model"])
    print("Holdout RMSE:", round(m["best_model_metrics"]["rmse"], 2))
    print("Next 28d total predicted orders:", m["predicted_total_28d_orders"])
