"""Rolling-origin backtest of the demand forecast on synthetic series.

Compares the engine's forecast with the old flat baseline (mean of the last 26 weeks) and
checks that the p10-p90 interval covers about 80% of actual weekly demand. Synthetic data only
validates the mechanics; thresholds must be re-checked on real history.

    python backtest/run_backtest.py
"""

import sys
from datetime import date, timedelta
from math import pi, sin

import numpy as np

from decision_engine.forecast import FORECAST_WINDOW_WEEKS, forecast_weekly_demand

HORIZON = 12
START = date(2022, 1, 3)
WEEKS = 52 * 4 + HORIZON  # 4 years of history plus the horizon used for scoring
ORIGINS_PER_SERIES = 40
SERIES_PER_KIND = 30


def make_series(kind: str, rng: np.random.Generator) -> np.ndarray:
    n = WEEKS + 2 * 52
    t = np.arange(n)
    base = rng.uniform(30, 200)
    cv = rng.uniform(0.05, 0.3)
    days = np.array([(START + timedelta(weeks=int(i))).timetuple().tm_yday for i in t])
    level = np.full(n, base)
    if kind == "trend_up":
        level = base * (1 + 0.006 * t)
    elif kind == "trend_down":
        level = base * (1 - 0.003 * t)
    elif kind == "seasonal":
        level = base * (1 + rng.uniform(0.25, 0.5) * np.sin(2 * pi * days / 365.25 + rng.uniform(0, 6)))
    elif kind == "seasonal_trend":
        level = base * (1 + 0.003 * t) * (1 + 0.35 * np.sin(2 * pi * days / 365.25 + rng.uniform(0, 6)))
    elif kind == "random_walk":
        level = base * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    shape = 1 / cv**2
    return rng.gamma(shape, level / shape)


def baseline_mean(history: np.ndarray) -> float:
    return float(history[-FORECAST_WINDOW_WEEKS:].mean())


def run(seed: int = 0, series_per_kind: int = SERIES_PER_KIND, origins: int = ORIGINS_PER_SERIES) -> dict:
    rng = np.random.default_rng(seed)
    results = {}
    for kind in ["flat", "trend_up", "trend_down", "seasonal", "seasonal_trend", "random_walk"]:
        err_new, err_base, cover, bias_new, bias_base, trend_used, seasonal_used, count = [], [], [], [], [], 0, 0, 0
        for _ in range(series_per_kind):
            series = make_series(kind, rng)
            for origin in rng.integers(2 * 52, len(series) - HORIZON, size=origins):
                history = series[:origin]
                starts = [START + timedelta(weeks=int(i)) for i in range(origin)]
                as_of = START + timedelta(weeks=int(origin))
                actual = series[origin : origin + HORIZON]
                fc = forecast_weekly_demand(list(zip(starts, history)), as_of, HORIZON)
                base = baseline_mean(history)
                w = np.asarray(fc.weekly_means)
                err_new.append(np.abs(w - actual).mean())
                err_base.append(np.abs(base - actual).mean())
                bias_new.append((w - actual).mean() / max(actual.mean(), 1e-9))
                bias_base.append((base - actual).mean() / max(actual.mean(), 1e-9))
                lo = np.maximum(0, w - 1.2815515655446004 * fc.cv * w)
                hi = w + 1.2815515655446004 * fc.cv * w
                cover.append(((actual >= lo) & (actual <= hi)).mean())
                trend_used += "trend" in fc.method
                seasonal_used += "seasonal" in fc.method
                count += 1
        results[kind] = {
            "mae_new": float(np.mean(err_new)),
            "mae_base": float(np.mean(err_base)),
            "bias_new": float(np.mean(bias_new)),
            "bias_base": float(np.mean(bias_base)),
            "coverage": float(np.mean(cover)),
            "trend_rate": trend_used / count,
            "seasonal_rate": seasonal_used / count,
        }
    return results


def main() -> int:
    results = run()
    print(f"{'kind':16}{'MAE new':>9}{'MAE base':>10}{'gain':>8}{'bias new':>10}{'bias base':>11}{'cover80':>9}{'trend%':>8}{'seas%':>7}")
    for kind, r in results.items():
        gain = 1 - r["mae_new"] / r["mae_base"]
        print(
            f"{kind:16}{r['mae_new']:9.2f}{r['mae_base']:10.2f}{gain:8.1%}{r['bias_new']:10.1%}"
            f"{r['bias_base']:11.1%}{r['coverage']:9.1%}{r['trend_rate']:8.0%}{r['seasonal_rate']:7.0%}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
