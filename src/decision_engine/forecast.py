"""Baseline demand forecast: mean and spread of the recent weeks.

This is a deliberately simple placeholder. A proper model (for example StatsForecast with
seasonality) can replace `forecast_weekly_demand` without touching the rest of the engine.
"""

from dataclasses import dataclass

import numpy as np

FORECAST_WINDOW_WEEKS = 26
Z_90 = 1.2815515655446004  # standard normal quantile for 10% / 90%


@dataclass(frozen=True)
class Forecast:
    mean: float
    std: float
    p10: float
    p90: float


def forecast_weekly_demand(weekly_qty: list[float]) -> Forecast:
    recent = np.asarray(weekly_qty[-FORECAST_WINDOW_WEEKS:], dtype=float)
    mean = float(recent.mean())
    std = float(recent.std(ddof=1)) if len(recent) > 1 else 0.0
    return Forecast(
        mean=mean,
        std=std,
        p10=max(0.0, mean - Z_90 * std),
        p90=mean + Z_90 * std,
    )
