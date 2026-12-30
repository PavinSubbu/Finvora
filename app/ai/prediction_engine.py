"""Lightweight deterministic expense forecasting methods.

All methods are pure Python and operate on chronological monthly totals.
They never inspect future values during backtesting and avoid heavy ML
dependencies on CPU-only hardware.
"""

import math

from app.ai.forecast_metrics import evaluate_predictions, naive_baseline, rolling_origin_backtest

METHOD_LABELS = {
    "naive": "Naive baseline (last month)",
    "seasonal_naive": "Seasonal naive (12-month season)",
    "moving_average": "Simple moving average",
    "weighted_moving_average": "Weighted moving average",
    "exponential_smoothing": "Exponential smoothing",
    "linear_trend": "Linear trend",
}


def simple_moving_average(history, window=3):
    values = [float(v) for v in history if v is not None]
    if not values:
        return 0.0
    window = max(1, min(int(window), len(values)))
    return sum(values[-window:]) / window


def weighted_moving_average(history, window=3):
    values = [float(v) for v in history if v is not None]
    if not values:
        return 0.0
    window = max(1, min(int(window), len(values)))
    recent = values[-window:]
    weights = list(range(1, len(recent) + 1))
    return sum(v * w for v, w in zip(recent, weights)) / sum(weights)


def exponential_smoothing(history, alpha=0.35):
    values = [float(v) for v in history if v is not None]
    if not values:
        return 0.0
    alpha = min(max(float(alpha), 0.01), 1.0)
    level = values[0]
    for value in values[1:]:
        level = alpha * value + (1.0 - alpha) * level
    return level


def linear_trend(history):
    values = [float(v) for v in history if v is not None]
    n = len(values)
    if n == 0:
        return 0.0
    if n == 1:
        return values[0]
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    denominator = sum((i - x_mean) ** 2 for i in range(n))
    if denominator <= 0:
        return y_mean
    slope = sum((i - x_mean) * (values[i] - y_mean) for i in range(n)) / denominator
    intercept = y_mean - slope * x_mean
    return max(0.0, intercept + slope * n)


def seasonal_naive(history):
    values = [float(v) for v in history if v is not None]
    if not values:
        return 0.0
    if len(values) >= 12:
        return values[-12]
    return values[-1]


def _method_fn(method):
    if method == "naive":
        return naive_baseline
    if method == "seasonal_naive":
        return seasonal_naive
    if method == "moving_average":
        return lambda h: simple_moving_average(h, 3)
    if method == "weighted_moving_average":
        return lambda h: weighted_moving_average(h, 3)
    if method == "exponential_smoothing":
        return lambda h: exponential_smoothing(h, 0.35)
    if method == "linear_trend":
        return linear_trend
    raise ValueError(f"Unknown forecast method: {method}")


def forecast_next(history, method="moving_average"):
    value = _method_fn(method)(list(history))
    if not math.isfinite(value):
        return 0.0
    return max(0.0, round(float(value), 2))


def forecast_horizon(history, method, horizon):
    """Recursive forecasts for 1..horizon months ahead."""

    work = [float(v) for v in history]
    output = []
    horizon = max(0, min(int(horizon), 60))
    for _ in range(horizon):
        predicted = forecast_next(work, method)
        output.append(round(predicted, 2))
        work.append(predicted)
    return output


def reliability_label(month_count, backtest_points, backtest_wape):
    """Documented reliability criteria based on history length and error.

    Insufficient Data: fewer than 3 months with recorded data.
    Limited History: 3-5 complete months.
    Higher Reliability: 12+ months AND at least 6 backtest points AND WAPE <= 40%.
    Moderate Reliability: 6-11 months, or 12+ months with weaker backtest evidence.
    """

    if month_count < 3:
        return "Insufficient Data"
    if month_count < 6:
        return "Limited History"
    if (
        month_count >= 12
        and (backtest_points or 0) >= 6
        and backtest_wape is not None
        and backtest_wape <= 40.0
    ):
        return "Higher Reliability"
    return "Moderate Reliability"


def select_forecast_method(series):
    """Backtest candidate methods chronologically and choose the best MAE."""

    values = [float(v) for v in series]
    n = len(values)
    if n == 0:
        return {
            "selected_method": "naive",
            "selected_label": METHOD_LABELS["naive"],
            "metrics": {},
            "naive_metrics": {"points": 0, "mae": None, "rmse": None, "wape": None},
            "backtest_points": 0,
            "reliability": "Insufficient Data",
            "explanation": "No historical expense months are available.",
        }

    if n < 3:
        method = "naive" if n == 1 else "moving_average"
        metrics = evaluate_predictions([])
        return {
            "selected_method": method,
            "selected_label": METHOD_LABELS[method],
            "metrics": {method: metrics},
            "naive_metrics": metrics,
            "backtest_points": 0,
            "reliability": "Insufficient Data",
            "explanation": "Fewer than 3 historical months are available for backtesting.",
        }

    candidate_methods = [
        "naive",
        "moving_average",
        "weighted_moving_average",
        "exponential_smoothing",
        "linear_trend",
    ]
    if n >= 12:
        candidate_methods.append("seasonal_naive")

    min_train = 3
    metrics_by_method = {}
    for method in candidate_methods:
        results = rolling_origin_backtest(values, _method_fn(method), min_train=min_train)
        metrics_by_method[method] = evaluate_predictions(results)

    scored = [
        (info["mae"], method)
        for method, info in metrics_by_method.items()
        if info["mae"] is not None
    ]
    if scored:
        scored.sort(key=lambda item: (item[0], item[1] != "moving_average", item[1]))
        selected = scored[0][1]
        best_metrics = metrics_by_method[selected]
    else:
        selected = "naive" if n == 1 else "moving_average"
        best_metrics = metrics_by_method[selected]

    points = max(
        (info["points"] for info in metrics_by_method.values()), default=0
    )
    reliability = reliability_label(n, points, best_metrics.get("wape"))
    return {
        "selected_method": selected,
        "selected_label": METHOD_LABELS[selected],
        "metrics": metrics_by_method,
        "naive_metrics": metrics_by_method["naive"],
        "backtest_points": points,
        "reliability": reliability,
        "explanation": (
            "Methods were compared using chronological rolling-origin backtesting "
            "against a naive baseline; the lowest MAE method was selected."
        ),
    }


def prediction_interval(predicted, method_metrics, backtest_points):
    """Return an 80% heuristic interval only when errors justify it."""

    if not method_metrics or (backtest_points or 0) < 4:
        return None
    rmse = method_metrics.get("rmse")
    if rmse is None or not math.isfinite(rmse) or rmse <= 0:
        return None
    margin = round(1.28 * float(rmse), 2)
    low = max(0.0, round(float(predicted) - margin, 2))
    high = round(float(predicted) + margin, 2)
    return {"low": low, "high": high, "basis": "80% interval from RMSE"}
