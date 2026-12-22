import math

import numpy as np
import pytest

from optengine import Contract, Market, NumericalLimitError
from optengine.bounds import discount_factor, price_bounds, zero_volatility_price
from tests.reference import AMERICAN, CALL, EUROPEAN, PUT, random_inputs


def test_discount_factor():
    assert discount_factor(0.05, 2.0) == pytest.approx(0.9048374180359595, rel=1e-15)
    assert discount_factor(-0.05, 2.0) > 1
    with pytest.raises(NumericalLimitError):
        discount_factor(-10.0, 100.0)


@pytest.mark.parametrize("style", [EUROPEAN, AMERICAN])
def test_price_at_expiry_is_the_payoff(style):
    market = Market(100, 0.05, 0.02)
    assert zero_volatility_price(Contract(CALL, 90, 0, style), market) == 10
    assert zero_volatility_price(Contract(PUT, 90, 0, style), market) == 0
    assert zero_volatility_price(Contract(PUT, 110, 0, style), market) == 10


def test_european_zero_volatility_uses_the_forward():
    market = Market(100, 0.05, 0.02)
    expected = 100 * math.exp(-0.02) - 100 * math.exp(-0.05)
    assert zero_volatility_price(Contract(CALL, 100, 1), market) == pytest.approx(expected)
    assert zero_volatility_price(Contract(PUT, 100, 1), market) == 0


def test_american_zero_volatility_can_be_best_strictly_before_expiry():
    """Worked example in MATHEMATICS section 5: worth exactly 25 at t* = ln(2)/0.04."""
    call = Contract(CALL, 100, 30, AMERICAN)
    market = Market(100, 0.08, 0.04)
    assert zero_volatility_price(call, market) == pytest.approx(25.0, abs=1e-12)
    # Checking only today (0) and expiry (about 21.05) would miss it.
    assert zero_volatility_price(Contract(CALL, 100, 30), market) == pytest.approx(
        21.0476, abs=1e-4
    )


@pytest.mark.parametrize("kind", [CALL, PUT])
def test_american_zero_volatility_matches_a_search_over_exercise_times(kind):
    for market, strike, expiry, _ in random_inputs(300, seed=11):
        expiry *= 10  # long expiries make interior turning points common
        times = np.linspace(0, expiry, 4001)
        path = market.spot * np.exp(-market.dividend_yield * times)
        sign = 1 if kind is CALL else -1
        searched = max(0.0, np.max(sign * (path - strike * np.exp(-market.rate * times))))
        found = zero_volatility_price(Contract(kind, strike, expiry, AMERICAN), market)
        assert found >= searched - 1e-10
        assert found == pytest.approx(searched, abs=1e-3)


def test_upper_bounds():
    market = Market(100, 0.05, 0.02)
    assert price_bounds(Contract(CALL, 90, 1), market)[1] == pytest.approx(100 * math.exp(-0.02))
    assert price_bounds(Contract(PUT, 90, 1), market)[1] == pytest.approx(90 * math.exp(-0.05))
    assert price_bounds(Contract(CALL, 90, 1, AMERICAN), market)[1] == 100
    assert price_bounds(Contract(PUT, 90, 1, AMERICAN), market)[1] == 90


def test_american_upper_bounds_rise_with_negative_rates_and_yields():
    market = Market(100, -0.05, -0.02)
    call = Contract(CALL, 90, 1, AMERICAN)
    put = Contract(PUT, 90, 1, AMERICAN)
    assert price_bounds(call, market)[1] == pytest.approx(100 * math.exp(0.02))
    assert price_bounds(put, market)[1] == pytest.approx(90 * math.exp(0.05))
