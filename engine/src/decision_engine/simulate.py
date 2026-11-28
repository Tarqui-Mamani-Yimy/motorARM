"""Monte Carlo evaluation. All options are evaluated on the SAME random scenarios
(common random numbers), so differences between options are not simulation noise.

Weekly model: at the start of each week arrivals are added to stock, then the week's demand
is served; unmet demand is lost (it costs `stockout_cost_per_unit`); end-of-week stock pays
holding cost. An order placed `delay_days` from now arrives after a lead time drawn from the
observed samples, and becomes available in the week that contains the arrival day.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np

from .models import OnOrder
from .options import OrderAction

EPSILON = 1e-9


@dataclass(frozen=True)
class Scenarios:
    demand: np.ndarray  # shape (scenarios, horizon_weeks)
    lead_days: np.ndarray  # shape (scenarios,)


@dataclass(frozen=True)
class Metrics:
    probability_no_stockout: float
    expected_total_cost: float
    probability_overstock: float


def draw_scenarios(
    rng: np.random.Generator,
    *,
    weekly_means: np.ndarray,
    cv: float,
    lead_time_samples: list[float],
    scenarios: int,
    horizon_weeks: int,
) -> Scenarios:
    """Gamma demand per week: mean from the forecast, spread from a common coefficient of variation."""
    means = np.asarray(weekly_means, dtype=float)
    if cv <= 0 or not np.any(means > 0):
        demand = np.tile(np.maximum(means, 0.0), (scenarios, 1))
    else:
        shape = 1.0 / cv**2
        scale = np.where(means > 0, means * cv**2, 1.0)
        demand = rng.gamma(shape, scale, size=(scenarios, horizon_weeks))
        demand = np.where(means > 0, demand, 0.0)
    lead_days = rng.choice(np.asarray(lead_time_samples, dtype=float), size=scenarios)
    return Scenarios(demand=demand, lead_days=lead_days)


def scheduled_arrivals(on_order: list[OnOrder], as_of: date, horizon_weeks: int) -> np.ndarray:
    arrivals = np.zeros(horizon_weeks)
    for item in on_order:
        week = max(0, (item.expected_date - as_of).days // 7)
        if week < horizon_weeks:
            arrivals[week] += item.qty
    return arrivals


def simulate(
    scenarios: Scenarios,
    *,
    start_stock: float,
    scheduled: np.ndarray,
    order: OrderAction | None,
    holding_cost: float,
    stockout_cost: float,
    ordering_cost: float,
    max_stock: float | None,
) -> Metrics:
    count, horizon = scenarios.demand.shape
    arrivals = np.tile(scheduled, (count, 1))
    if order is not None:
        arrival_week = np.floor((order.delay_days + scenarios.lead_days) / 7).astype(int)
        rows = np.nonzero(arrival_week < horizon)[0]
        arrivals[rows, arrival_week[rows]] += order.qty

    stock = np.full(count, start_stock, dtype=float)
    stockout = np.zeros(count, dtype=bool)
    overstock = np.zeros(count, dtype=bool)
    shortage_total = np.zeros(count)
    holding_total = np.zeros(count)

    for week in range(horizon):
        stock = stock + arrivals[:, week]
        sold = np.minimum(stock, scenarios.demand[:, week])
        shortage = scenarios.demand[:, week] - sold
        stock = stock - sold
        stockout |= shortage > EPSILON
        shortage_total += shortage
        holding_total += holding_cost * stock
        if max_stock is not None:
            overstock |= stock > max_stock + EPSILON

    cost = holding_total + stockout_cost * shortage_total
    if order is not None:
        cost = cost + ordering_cost

    return Metrics(
        probability_no_stockout=float(1.0 - stockout.mean()),
        expected_total_cost=float(cost.mean()),
        probability_overstock=float(overstock.mean()),
    )
