"""Candidate order generation. `no_order` is added by the service, not here."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .errors import EngineError
from .models import Constraints

COVER_WEEKS = (1, 2, 3, 4, 6, 8)
ORDER_DELAYS_DAYS = (0, 7, 14, 21, 28)
# Margins over the net shortfall for the orders that cover the whole horizon.
HORIZON_COVER_MARGINS = (1.0, 1.2, 1.4)
EPSILON = 1e-9


@dataclass(frozen=True)
class OrderAction:
    qty: float
    delay_days: int


def _ceil_to(value: float, step: float) -> float:
    return math.ceil(round(value / step, 9)) * step


def _floor_to(value: float, step: float) -> float:
    return math.floor(round(value / step, 9)) * step


def _demand_over(weekly_means: Sequence[float], weeks: int) -> float:
    """Forecast demand of the next `weeks` weeks; beyond the forecast horizon, repeat its average."""
    known = list(weekly_means[:weeks])
    average = sum(weekly_means) / len(weekly_means)
    return sum(known) + average * (weeks - len(known))


def generate_orders(
    *,
    weekly_means: Sequence[float],
    position: float,
    unit_cost: float,
    constraints: Constraints,
    horizon_weeks: int,
) -> tuple[list[OrderAction], list[str]]:
    """Return candidate orders and warnings.

    Raises INFEASIBLE_CONSTRAINTS when the constraints contradict each other, meaning no order
    could ever satisfy them. If only the current stock position blocks ordering (it is already
    near `max_stock`), returns no orders plus a warning instead.
    """
    step = constraints.order_multiple or 1.0
    smallest = _ceil_to(max(constraints.min_order_qty or 0.0, step), step)

    if (
        constraints.max_budget is not None
        and unit_cost > 0
        and smallest * unit_cost > constraints.max_budget + EPSILON
    ):
        raise EngineError(
            "INFEASIBLE_CONSTRAINTS",
            "The smallest allowed order exceeds max_budget.",
            {
                "smallest_order_qty": smallest,
                "smallest_order_value": round(smallest * unit_cost, 2),
                "max_budget": constraints.max_budget,
            },
        )
    if constraints.max_stock is not None and smallest > constraints.max_stock + EPSILON:
        raise EngineError(
            "INFEASIBLE_CONSTRAINTS",
            "The smallest allowed order exceeds max_stock.",
            {"smallest_order_qty": smallest, "max_stock": constraints.max_stock},
        )

    cap = math.inf
    if constraints.max_budget is not None and unit_cost > 0:
        cap = min(cap, constraints.max_budget / unit_cost)
    if constraints.max_stock is not None:
        cap = min(cap, constraints.max_stock - position)

    if cap < smallest - EPSILON:
        return [], ["MAX_STOCK_BLOCKS_ORDERS"]
    cap_qty = _floor_to(cap, step) if math.isfinite(cap) else math.inf

    quantities: set[float] = set()
    if any(m > 0 for m in weekly_means):
        for weeks in COVER_WEEKS:
            qty = max(_ceil_to(_demand_over(weekly_means, weeks), step), smallest)
            quantities.add(min(qty, cap_qty))
        # One order is the only replenishment inside the horizon, so also offer orders that cover
        # all of it. Without them, a low-stock item can never reach any service level and every
        # option shows the same ~0% no-stockout probability.
        shortfall = sum(weekly_means) - position
        if shortfall > 0:
            for margin in HORIZON_COVER_MARGINS:
                qty = max(_ceil_to(shortfall * margin, step), smallest)
                quantities.add(min(qty, cap_qty))

    delays = [d for d in ORDER_DELAYS_DAYS if d < horizon_weeks * 7]
    orders = [OrderAction(qty=q, delay_days=d) for q in sorted(quantities) for d in delays]
    return orders, []
