"""Orchestrates forecast -> option generation -> simulation -> ranking."""

import secrets
from datetime import datetime, timedelta, timezone

import numpy as np

from . import ENGINE_VERSION
from .errors import EngineError
from .forecast import forecast_weekly_demand
from .models import ReplenishmentRequest
from .options import OrderAction, generate_orders
from .simulate import Metrics, draw_scenarios, scheduled_arrivals, simulate

MIN_HISTORY_WEEKS = 12
SHORT_HISTORY_WEEKS = 26
TOP_OPTIONS = 3
EPSILON = 1e-9


def _number(value: float) -> float | int:
    value = float(value)
    return int(value) if value.is_integer() else value


def _rank_key(entry: tuple[OrderAction | None, Metrics]):
    action, metrics = entry
    qty = action.qty if action else 0.0
    delay = action.delay_days if action else 0
    return (metrics.expected_total_cost, -metrics.probability_no_stockout, qty, delay)


def _sort_evaluated(evaluated: list, floor: float | None) -> tuple[list, bool]:
    """Rank options. Returns (sorted options, whether the service-level floor is achievable).

    Without a floor: by expected cost. With a floor: options that meet it come first, by
    expected cost. If none meets it, fall back to the highest service level so the caller
    still gets the best effort, and report it through a warning.
    """
    if floor is None:
        return sorted(evaluated, key=_rank_key), True

    def meets(metrics: Metrics) -> bool:
        return metrics.probability_no_stockout >= floor - EPSILON

    if any(meets(metrics) for _, metrics in evaluated):
        return sorted(evaluated, key=lambda e: (not meets(e[1]), *_rank_key(e))), True
    return (
        sorted(evaluated, key=lambda e: (-e[1].probability_no_stockout, *_rank_key(e))),
        False,
    )


def _best_date_per_quantity(ranked: list) -> list:
    """Keep the first (best-ranked) entry for each order quantity and for no_order.

    Orders of the same size on different dates have nearly identical metrics; listing them all
    would fill the top of the response with one decision instead of distinct alternatives.
    """
    seen: set[float | None] = set()
    kept = []
    for action, metrics in ranked:
        key = None if action is None else action.qty
        if key not in seen:
            seen.add(key)
            kept.append((action, metrics))
    return kept


def evaluate_replenishment(req: ReplenishmentRequest) -> dict:
    weeks = sorted(req.history.weekly_demand, key=lambda w: w.week_start)
    if len(weeks) < MIN_HISTORY_WEEKS:
        raise EngineError(
            "INSUFFICIENT_HISTORY",
            "Not enough demand history to forecast.",
            {"weeks_received": len(weeks), "weeks_required": MIN_HISTORY_WEEKS},
        )

    params = req.params
    forecast = forecast_weekly_demand(
        [(w.week_start, w.qty) for w in weeks], req.as_of, params.horizon_weeks
    )
    state = req.current_state
    start_stock = max(0.0, state.on_hand - state.reserved)
    position = start_stock + sum(o.qty for o in state.on_order)

    orders, warnings = generate_orders(
        weekly_means=forecast.weekly_means,
        position=position,
        unit_cost=req.costs.unit_cost,
        constraints=req.constraints,
        horizon_weeks=params.horizon_weeks,
    )
    if len(weeks) < SHORT_HISTORY_WEEKS:
        warnings.insert(0, "SHORT_HISTORY")

    seed = params.seed if params.seed is not None else secrets.randbelow(2**31)
    rng = np.random.default_rng(seed)
    lead_samples = req.history.lead_time_days_samples
    scenarios = draw_scenarios(
        rng,
        weekly_means=np.asarray(forecast.weekly_means),
        cv=forecast.cv,
        lead_time_samples=lead_samples,
        scenarios=params.scenarios,
        horizon_weeks=params.horizon_weeks,
    )
    scheduled = scheduled_arrivals(state.on_order, req.as_of, params.horizon_weeks)

    evaluated = []
    for action in [None, *orders]:
        metrics = simulate(
            scenarios,
            start_stock=start_stock,
            scheduled=scheduled,
            order=action,
            holding_cost=req.costs.holding_cost_per_unit_per_week,
            stockout_cost=req.costs.stockout_cost_per_unit,
            ordering_cost=req.costs.ordering_cost_per_order,
            max_stock=req.constraints.max_stock,
        )
        evaluated.append((action, metrics))
    evaluated, achievable = _sort_evaluated(evaluated, req.constraints.min_service_level)
    evaluated = _best_date_per_quantity(evaluated)
    if not achievable:
        warnings.append("SERVICE_LEVEL_NOT_ACHIEVABLE")

    ranked = [(rank, action, metrics) for rank, (action, metrics) in enumerate(evaluated, start=1)]
    shown = [entry for entry in ranked if entry[0] <= TOP_OPTIONS]
    if not any(action is None for _, action, _ in shown):
        shown.append(next(entry for entry in ranked if entry[1] is None))

    options = []
    for rank, action, metrics in shown:
        if action is None:
            action_body = {"type": "no_order"}
        else:
            order_date = req.as_of + timedelta(days=action.delay_days)
            action_body = {
                "type": "order",
                "order_qty": _number(action.qty),
                "order_date": order_date.isoformat(),
            }
        options.append(
            {
                "option_id": f"opt-{rank}",
                "rank": rank,
                "action": action_body,
                "metrics": {
                    "probability_no_stockout": round(metrics.probability_no_stockout, 4),
                    "expected_total_cost": round(metrics.expected_total_cost, 2),
                    "probability_overstock": round(metrics.probability_overstock, 4),
                },
            }
        )

    return {
        "request_id": req.request_id,
        "engine_version": ENGINE_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "currency": req.currency,
        "recommended_option_id": "opt-1",
        "options": options,
        "assumptions": {
            "scenarios": params.scenarios,
            "seed": seed,
            "horizon_weeks": params.horizon_weeks,
            "history_weeks": len(weeks),
            "forecast_weekly_demand_mean": round(forecast.mean, 2),
            "forecast_weekly_demand_p10": round(forecast.p10, 2),
            "forecast_weekly_demand_p90": round(forecast.p90, 2),
            "forecast_method": forecast.method,
            "lead_time_days_mean": round(float(np.mean(lead_samples)), 2),
        },
        "warnings": warnings,
    }
