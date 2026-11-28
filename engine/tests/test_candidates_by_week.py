from decision_engine.models import Constraints
from decision_engine.options import generate_orders


def quantities(weekly_means):
    orders, _ = generate_orders(
        weekly_means=weekly_means,
        position=0,
        unit_cost=1,
        constraints=Constraints(),
        horizon_weeks=len(weekly_means),
    )
    return {o.qty for o in orders}


def test_flat_forecast_gives_multiples_of_the_mean_plus_orders_that_cover_the_horizon():
    # 1,2,3,4,6,8 weeks of cover; then the whole 12-week horizon (600) with 0%, 20% and 40% margin.
    assert quantities([50.0] * 12) == {50.0, 100.0, 150.0, 200.0, 300.0, 400.0, 600.0, 720.0, 840.0}


def test_a_coming_peak_pushes_the_candidate_quantities_up():
    flat = quantities([50.0] * 12)
    peak = quantities([50.0] * 4 + [100.0] * 8)
    assert max(peak) > max(flat)
    # 4 weeks of cover = 4 x 50; 6 weeks = 200 + 2 x 100; 8 weeks = 200 + 4 x 100
    assert {200.0, 400.0, 600.0} <= peak
