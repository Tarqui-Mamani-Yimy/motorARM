"""Request models. They mirror openapi/v1.yaml; unknown fields are rejected on purpose."""

from datetime import date
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, Field

NonNegative = Annotated[float, Field(ge=0)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Item(Strict):
    item_id: str = Field(min_length=1, max_length=140)
    uom: str = Field(min_length=1, max_length=40)


class OnOrder(Strict):
    qty: float = Field(gt=0)
    expected_date: date


class CurrentState(Strict):
    on_hand: NonNegative
    reserved: NonNegative = 0
    on_order: list[OnOrder] = Field(max_length=200)


class WeeklyDemand(Strict):
    week_start: date
    qty: NonNegative


class History(Strict):
    weekly_demand: list[WeeklyDemand] = Field(max_length=1040)
    lead_time_days_samples: list[NonNegative] = Field(min_length=1, max_length=2000)


class Costs(Strict):
    unit_cost: NonNegative
    holding_cost_per_unit_per_week: NonNegative
    stockout_cost_per_unit: NonNegative
    ordering_cost_per_order: NonNegative


class Constraints(Strict):
    min_order_qty: Optional[NonNegative] = None
    order_multiple: Optional[float] = Field(default=None, gt=0)
    max_budget: Optional[NonNegative] = None
    max_stock: Optional[float] = Field(default=None, gt=0)
    min_service_level: Optional[float] = Field(default=None, ge=0, le=1)


class Params(Strict):
    horizon_weeks: int = Field(default=12, ge=1, le=52)
    scenarios: int = Field(default=1000, ge=100, le=10000)
    seed: Optional[int] = None


class ReplenishmentRequest(Strict):
    request_id: str = Field(min_length=1, max_length=128)
    as_of: date
    currency: str = Field(min_length=3, max_length=3)
    item: Item
    current_state: CurrentState
    history: History
    costs: Costs
    constraints: Constraints = Field(default_factory=Constraints)
    params: Params = Field(default_factory=Params)
