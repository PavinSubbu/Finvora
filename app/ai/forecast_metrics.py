"""Forecast accuracy metrics and leak-free rolling-origin backtesting."""

import math


def mae(actuals, predictions):
    pairs = [(float(a), float(p)) for a, p in zip(actuals, predictions)]
    if not pairs:
        return None
    return sum(abs(a - p) for a, p in pairs) / len(pairs)


def rmse(actuals, predictions):
    pairs = [(float(a), float(p)) for a, p in zip(actuals, predictions)]
    if not pairs:
        return None
    return math.sqrt(sum((a - p) ** 2 for a, p in pairs) / len(pairs))


def wape(actuals, predictions):
    """Weighted Absolute Percentage Error (sum abs error / sum actual)."""

    pairs = [(float(a), float(p)) for a, p in zip(actuals, predictions)]
    total = sum(abs(a) for a, _ in pairs)
    if not pairs or total <= 0:
        return None
    return sum(abs(a - p) for a, p in pairs) / total * 100.0


def rolling_origin_backtest(series, method_fn, min_train=3):
    """Chronological backtest: predict t using only series[:t]."""

    values = [float(v) for v in series]
    results = []
    if len(values) <= min_train:
        return results
    for origin in range(min_train, len(values)):
        train = values[:origin]
        actual = values[origin]
        try:
            predicted = float(method_fn(train))
        except Exception:
            continue
        if not math.isfinite(predicted):
            continue
        predicted = max(0.0, predicted)
        results.append(
            {
                "origin_index": origin,
                "actual": actual,
                "predicted": round(predicted, 2),
            }
        )
    return results


def evaluate_predictions(results):
    if not results:
        return {
            "points": 0,
            "mae": None,
            "rmse": None,
            "wape": None,
        }
    actuals = [row["actual"] for row in results]
    preds = [row["predicted"] for row in results]
    return {
        "points": len(results),
        "mae": round(mae(actuals, preds), 2),
        "rmse": round(rmse(actuals, preds), 2),
        "wape": round(wape(actuals, preds), 2) if wape(actuals, preds) is not None else None,
    }


def naive_baseline(history):
    """Naive forecast: repeat the most recent observed value."""

    if not history:
        return 0.0
    return float(history[-1])
