from datetime import date, timedelta
from math import pi, sin

import numpy as np
import pytest

from decision_engine.forecast import UNCERTAINTY_INFLATION, forecast_weekly_demand

AS_OF = date(2026, 11, 30)
HORIZON = 12


def weeks_ending_before(as_of, quantities):
    """Weekly history, oldest first, last week starting one week before `as_of`."""
    start = as_of - timedelta(weeks=len(quantities))
    return [(start + timedelta(weeks=i), q) for i, q in enumerate(quantities)]


def noisy(base, count, seed=1, cv=0.05):
    rng = np.random.default_rng(seed)
    return [max(0.0, float(base * (1 + cv * rng.standard_normal()))) for _ in range(count)]


def forecast(quantities, as_of=AS_OF, horizon=HORIZON):
    return forecast_weekly_demand(weeks_ending_before(as_of, quantities), as_of, horizon)


def seasonal_history(as_of, years, amplitude=0.4, base=100.0, cv=0.03, seed=2):
    count = 52 * years
    start = as_of - timedelta(weeks=count)
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        week_start = start + timedelta(weeks=i)
        phase = 2 * pi * (week_start.timetuple().tm_yday / 365.25)
        out.append(max(0.0, base * (1 + amplitude * sin(phase)) * (1 + cv * rng.standard_normal())))
    return out


def test_flat_history_keeps_the_plain_mean_and_an_inflated_spread():
    quantities = noisy(50, 20)
    result = forecast(quantities)
    recent = np.asarray(quantities)
    assert result.method == "flat"
    assert result.mean == pytest.approx(recent.mean())
    assert result.std == pytest.approx(recent.std(ddof=1) * UNCERTAINTY_INFLATION)
    assert len(result.weekly_means) == HORIZON
    assert all(m == pytest.approx(recent.mean()) for m in result.weekly_means)


def test_rising_demand_is_projected_above_the_plain_mean():
    quantities = [40 + 2 * i + d for i, d in enumerate(noisy(0, 26, cv=0))]
    quantities = [q + n for q, n in zip(quantities, np.random.default_rng(3).normal(0, 1, 26))]
    result = forecast(quantities)
    assert result.method == "trend"
    assert result.weekly_means[0] > np.mean(quantities[-26:])
    assert result.weekly_means[-1] > result.weekly_means[0]


def test_falling_demand_is_projected_below_the_plain_mean_and_never_negative():
    quantities = [60 - 2.2 * i + n for i, n in enumerate(np.random.default_rng(4).normal(0, 1, 26))]
    result = forecast([max(0.0, q) for q in quantities])
    assert result.method == "trend"
    assert result.weekly_means[0] < np.mean(quantities)
    assert min(result.weekly_means) >= 0.0


def test_trend_is_damped_so_it_does_not_explode_over_a_long_horizon():
    quantities = [40 + 2 * i + n for i, n in enumerate(np.random.default_rng(5).normal(0, 1, 26))]
    result = forecast(quantities, horizon=52)
    undamped = quantities[-1] + 2 * 52
    assert result.weekly_means[-1] < undamped


def test_a_trend_inside_the_noise_is_ignored():
    rng = np.random.default_rng(6)
    quantities = [float(50 + rng.normal(0, 8)) for _ in range(26)]
    result = forecast(quantities)
    assert result.method == "flat"


def test_two_years_of_seasonal_history_raise_the_forecast_before_a_peak():
    as_of = date(2026, 3, 30)  # the sine peaks around late June, so demand is climbing
    history = seasonal_history(as_of, years=3)
    seasonal = forecast(history, as_of=as_of, horizon=12)
    flat = np.mean(history[-26:])
    assert "seasonal" in seasonal.method
    assert seasonal.mean > flat * 1.05


def test_seasonality_is_not_used_with_less_than_two_years():
    as_of = date(2026, 3, 30)
    history = seasonal_history(as_of, years=1)
    assert "seasonal" not in forecast(history, as_of=as_of).method


def test_flat_two_year_history_is_not_called_seasonal():
    as_of = date(2026, 3, 30)
    history = noisy(100, 104, seed=7, cv=0.05)
    assert "seasonal" not in forecast(history, as_of=as_of).method


def test_percentiles_bracket_the_mean_in_every_case():
    for result in (forecast(noisy(50, 20)), forecast([40 + 2 * i for i in range(26)])):
        assert 0 <= result.p10 <= result.mean <= result.p90


def test_a_rising_series_changes_the_decision_and_the_contract_still_validates():
    from copy import deepcopy

    from fastapi.testclient import TestClient

    from decision_engine.api import app
    from tests.test_service_level import EXAMPLE_REQUEST, validate_contract

    def with_demand(values):
        req = deepcopy(EXAMPLE_REQUEST)
        req["constraints"].pop("min_service_level", None)
        start = date(2026, 11, 28) - timedelta(weeks=len(values))
        req["history"]["weekly_demand"] = [
            {"week_start": (start + timedelta(weeks=i)).isoformat(), "qty": q}
            for i, q in enumerate(values)
        ]
        return req

    client = TestClient(app)
    rng = np.random.default_rng(9)
    flat = [float(50 + rng.normal(0, 2)) for _ in range(26)]
    rising = [float(30 + 2 * i + rng.normal(0, 2)) for i in range(26)]  # same-ish mean, rising

    flat_body = client.post("/v1/decisions/replenishment", json=with_demand(flat)).json()
    rising_body = client.post("/v1/decisions/replenishment", json=with_demand(rising)).json()

    validate_contract("ReplenishmentResponse", rising_body)
    assert flat_body["assumptions"]["forecast_method"] == "flat"
    assert rising_body["assumptions"]["forecast_method"] == "trend"
    assert (
        rising_body["assumptions"]["forecast_weekly_demand_mean"]
        > flat_body["assumptions"]["forecast_weekly_demand_mean"]
    )


@pytest.mark.parametrize("seed", range(8))
def test_noisy_flat_history_is_not_mistaken_for_seasonal(seed):
    as_of = date(2026, 3, 30)
    rng = np.random.default_rng(seed)
    history = [float(rng.gamma(11, 100 / 11)) for _ in range(208)]  # cv about 0.3
    assert "seasonal" not in forecast(history, as_of=as_of).method
