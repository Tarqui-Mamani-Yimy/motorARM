"""Demand forecast: level, damped trend and yearly seasonality, each used only with evidence.

Steps (all deterministic):
1. Seasonality: needs at least two years of weekly history. A seasonal index per week of the
   year is estimated from the ratio to a centered 52-week moving average and is used only if
   its amplitude is material (otherwise it would just be noise).
2. Level and trend: ordinary least squares over the last `FORECAST_WINDOW_WEEKS` of the
   deseasonalized series. The slope is used only if it is statistically distinguishable from
   zero (|t| >= `TREND_T_THRESHOLD`), and it is damped so it does not explode over a long horizon.
3. Spread: residual coefficient of variation (inflated, see UNCERTAINTY_INFLATION), applied to each week's mean.

With no trend and no seasonality this reduces to the mean and standard deviation of the last
26 weeks, which is what the engine did before.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

FORECAST_WINDOW_WEEKS = 26
TREND_T_THRESHOLD = 2.5
TREND_DAMPING = 0.9
SEASONAL_MIN_WEEKS = 104
SEASONAL_MIN_STD = 0.08
SEASONAL_SNR = 2.5  # profile spread must exceed this many standard errors of pure noise
SEASONAL_CLIP = (0.4, 2.5)
SEASONAL_SMOOTH_BUCKETS = 1  # each bucket also uses its neighbours, circularly
BUCKETS = 53
# Residual spread measured in-sample understates out-of-sample error (the level drifts, the
# estimate itself is noisy). Backtests on synthetic series gave p10-p90 coverage of 67-77% against
# the 80% target; 1.2 brings the average over series types to about 80%. Re-check on real data.
UNCERTAINTY_INFLATION = 1.2
Z_90 = 1.2815515655446004  # standard normal quantile for 10% / 90%


@dataclass(frozen=True)
class Forecast:
    mean: float  # average of the weekly means over the horizon
    std: float
    p10: float
    p90: float
    weekly_means: tuple[float, ...]
    cv: float  # coefficient of variation applied to every week
    method: str  # "flat", "trend", "seasonal" or "trend+seasonal"


def _bucket(day: date) -> int:
    return min(BUCKETS - 1, (day.timetuple().tm_yday - 1) // 7)


def _seasonal_profile(starts: list[date], qty: np.ndarray) -> np.ndarray | None:
    """Multiplicative index per week-of-year bucket, or None if there is no usable seasonality."""
    if len(qty) < SEASONAL_MIN_WEEKS:
        return None
    half = 26
    ratios = np.full(len(qty), np.nan)
    for i in range(half, len(qty) - half):
        average = qty[i - half : i + half].mean()
        if average > 0:
            ratios[i] = qty[i] / average
    buckets = np.array([_bucket(d) for d in starts])
    profile = np.ones(BUCKETS)
    counts = np.zeros(BUCKETS)
    for b in range(BUCKETS):
        near = [(b + k) % BUCKETS for k in range(-SEASONAL_SMOOTH_BUCKETS, SEASONAL_SMOOTH_BUCKETS + 1)]
        values = ratios[np.isin(buckets, near) & ~np.isnan(ratios)]
        if len(values) >= 4:
            profile[b] = values.mean()
            counts[b] = len(values)
    profile = np.clip(profile / profile.mean(), *SEASONAL_CLIP)

    # Noise floor: the ratios' own spread says how large a profile can look by chance.
    valid = ~np.isnan(ratios)
    if valid.sum() < 2 or counts.max() < 4:
        return None
    fitted = profile[buckets]
    noise = float(np.nanstd(ratios - fitted))
    standard_error = noise / np.sqrt(counts[counts > 0].mean())
    if profile.std() < max(SEASONAL_MIN_STD, SEASONAL_SNR * standard_error):
        return None
    return profile


def _fit_trend(z: np.ndarray) -> tuple[float, float, float] | None:
    """Return (level at the last point, slope per week, residual std) if the slope is real."""
    n = len(z)
    if n < 3:
        return None
    x = np.arange(n, dtype=float)
    slope, intercept = np.polyfit(x, z, 1)
    residuals = z - (intercept + slope * x)
    dof = n - 2
    sigma = float(np.sqrt((residuals**2).sum() / dof))
    sxx = float(((x - x.mean()) ** 2).sum())
    if sigma <= 0:
        return (float(intercept + slope * x[-1]), float(slope), 0.0) if slope != 0 else None
    t_stat = abs(slope) / (sigma / np.sqrt(sxx))
    if t_stat < TREND_T_THRESHOLD:
        return None
    return float(intercept + slope * x[-1]), float(slope), sigma


def forecast_weekly_demand(
    weeks: list[tuple[date, float]], as_of: date, horizon_weeks: int
) -> Forecast:
    starts = [d for d, _ in weeks]
    qty = np.asarray([q for _, q in weeks], dtype=float)

    profile = _seasonal_profile(starts, qty)

    def index(day: date) -> float:
        return 1.0 if profile is None else float(profile[_bucket(day)])

    recent_starts = starts[-FORECAST_WINDOW_WEEKS:]
    recent = qty[-FORECAST_WINDOW_WEEKS:]
    z = recent / np.array([index(d) for d in recent_starts])

    gap = max(0, round((as_of - starts[-1]).days / 7) - 1)
    future_days = [as_of + timedelta(weeks=h) for h in range(horizon_weeks)]
    steps = np.arange(1, horizon_weeks + 1) + gap
    # damped cumulative step: phi + phi^2 + ... + phi^k
    damped = np.array([sum(TREND_DAMPING**j for j in range(1, int(k) + 1)) for k in steps])

    trend = _fit_trend(z)
    if trend is not None:
        level, slope, sigma = trend
        base = level + slope * damped
        base = np.maximum(base, 0.0)
        reference = max(float(z.mean()), 1e-9)
        cv = sigma / reference
        method = "trend"
    else:
        base = np.full(horizon_weeks, float(z.mean()))
        std = float(z.std(ddof=1)) if len(z) > 1 else 0.0
        cv = std / z.mean() if z.mean() > 0 else 0.0
        method = "flat"

    cv = cv * UNCERTAINTY_INFLATION
    seasonal = profile is not None
    weekly = base * np.array([index(d) for d in future_days])
    if seasonal:
        method = "trend+seasonal" if trend is not None else "seasonal"

    mean = float(weekly.mean())
    std = float(cv * mean)
    return Forecast(
        mean=mean,
        std=std,
        p10=max(0.0, mean - Z_90 * std),
        p90=mean + Z_90 * std,
        weekly_means=tuple(float(v) for v in weekly),
        cv=float(cv),
        method=method,
    )
