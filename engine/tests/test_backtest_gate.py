"""Small synthetic backtest as a regression gate for the forecast (full run: backtest/run_backtest.py)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backtest"))
import run_backtest  # noqa: E402


@pytest.fixture(scope="module")
def results():
    return run_backtest.run(seed=11, series_per_kind=8, origins=10)


def gain(r):
    return 1 - r["mae_new"] / r["mae_base"]


def test_seasonal_series_improve_a_lot_over_the_flat_baseline(results):
    assert gain(results["seasonal"]) > 0.30
    assert gain(results["seasonal_trend"]) > 0.30


def test_strong_downward_trends_improve(results):
    assert gain(results["trend_down"]) > 0.05


def test_flat_series_are_not_made_materially_worse_and_seasonality_is_not_invented(results):
    assert gain(results["flat"]) > -0.08
    assert results["flat"]["seasonal_rate"] == 0.0


def test_interval_coverage_is_near_the_80_percent_target_on_every_kind(results):
    for kind, r in results.items():
        assert 0.68 <= r["coverage"] <= 0.92, kind
