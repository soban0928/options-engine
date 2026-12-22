import math

import pytest

from optengine import Contract, InvalidInputError, Market, NumericalLimitError
from optengine.black_scholes import price
from optengine.bounds import price_bounds
from tests.reference import AMERICAN, BY_NAME, CALL, CASES, PUT, integrated_price, random_inputs

KINDS = [CALL, PUT]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_reference_prices(case, kind):
    """Tolerance 1e-10: double-precision rounding is about 1e-14 at this scale."""
    result = price(case.contract(kind), case.market, case.volatility)
    assert result == pytest.approx(case.value(kind), abs=1e-10)


@pytest.mark.parametrize("kind", KINDS)
def test_agrees_with_numerical_integration(kind):
    """An independent route: integrate the payoff, without the closed formula."""
    for market, strike, expiry, volatility in random_inputs(100, seed=1):
        contract = Contract(kind, strike, expiry)
        expected = integrated_price(contract, market, volatility)
        assert price(contract, market, volatility) == pytest.approx(expected, abs=1e-9)


def test_put_call_parity():
    for market, strike, expiry, volatility in random_inputs(500, seed=2):
        call = price(Contract(CALL, strike, expiry), market, volatility)
        put = price(Contract(PUT, strike, expiry), market, volatility)
        forward_value = market.spot * math.exp(-market.dividend_yield * expiry)
        forward_value -= strike * math.exp(-market.rate * expiry)
        assert call - put == pytest.approx(forward_value, abs=1e-12 * max(market.spot, strike))


@pytest.mark.parametrize("kind", KINDS)
def test_prices_lie_strictly_inside_the_bounds(kind):
    """Strict where time value is far above rounding, so clamping cannot hide an error."""
    checked = 0
    for market, strike, expiry, volatility in random_inputs(500, seed=3):
        contract = Contract(kind, strike, expiry)
        lower, upper = price_bounds(contract, market)
        value = price(contract, market, volatility)
        assert lower <= value <= upper
        if volatility * math.sqrt(expiry) > 0.3:
            assert lower < value < upper
            checked += 1
    assert checked > 200


def test_monotonicity_in_every_input_except_expiry():
    def value(kind, market, strike, expiry, volatility):
        return price(Contract(kind, strike, expiry), market, volatility)

    tiny = 1e-11  # allows for rounding where the price is almost flat
    for market, k, t, v in random_inputs(300, seed=4):
        s, r, q = market.spot, market.rate, market.dividend_yield
        for kind, sign in ((CALL, 1), (PUT, -1)):
            base = value(kind, market, k, t, v)
            assert sign * (value(kind, Market(s * 1.01, r, q), k, t, v) - base) >= -tiny
            assert sign * (value(kind, market, k * 1.01, t, v) - base) <= tiny
            assert sign * (value(kind, Market(s, r + 0.01, q), k, t, v) - base) >= -tiny
            assert sign * (value(kind, Market(s, r, q + 0.01), k, t, v) - base) <= tiny
            assert value(kind, market, k, t, v + 0.01) - base >= -tiny


@pytest.mark.parametrize("kind", KINDS)
def test_price_is_convex_in_strike(kind):
    for market, strike, expiry, volatility in random_inputs(300, seed=5):
        low, mid, high = (
            price(Contract(kind, strike * factor, expiry), market, volatility)
            for factor in (0.95, 1.0, 1.05)
        )
        assert low + high - 2 * mid >= -1e-11


def test_european_price_can_fall_as_expiry_grows():
    """Why there is no general monotonicity test in expiry (MATHEMATICS section 5)."""
    put_market, call_market = Market(100, 0.08), Market(100, 0.02, 0.08)
    puts = [price(Contract(PUT, 150, t), put_market, 0.2) for t in (0.25, 1, 2, 5)]
    calls = [price(Contract(CALL, 60, t), call_market, 0.2) for t in (0.25, 1, 2, 5)]
    assert puts == sorted(puts, reverse=True)
    assert calls == sorted(calls, reverse=True)


def test_scaling_spot_and_strike_scales_the_price():
    case = BY_NAME["B3"]
    base = price(case.contract(CALL), case.market, case.volatility)
    scaled = price(Contract(CALL, 10_500, 0.75), Market(10_000, 0.04, 0.02), 0.25)
    assert scaled == pytest.approx(100 * base, rel=1e-13)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("strike", [90, 110])
def test_expiry_and_zero_volatility_limits(kind, strike):
    market = Market(100, 0.05, 0.02)
    payoff = max((100 - strike) * (1 if kind is CALL else -1), 0)
    assert price(Contract(kind, strike, 0), market, 0.2) == payoff
    assert price(Contract(kind, strike, 1e-8), market, 0.2) == pytest.approx(payoff, abs=1e-6)

    certain = price(Contract(kind, strike, 1), market, 0.0)
    assert price(Contract(kind, strike, 1), market, 1e-4) == pytest.approx(certain, abs=1e-10)


def test_at_the_money_forward_is_continuous_as_volatility_vanishes():
    """At the kink the price behaves like S w / sqrt(2 pi), so it still tends to zero."""
    for volatility in (1e-3, 1e-6, 1e-12):
        value = price(Contract(CALL, 100, 1), Market(100, 0.0), volatility)
        assert value == pytest.approx(
            100 * volatility / math.sqrt(2 * math.pi), abs=1e-7 * volatility**0.5
        )


def test_far_tail_put_keeps_relative_accuracy():
    """1 - N(x) would return exactly zero here."""
    contract, market = Contract(PUT, 40, 0.25), Market(100, 0.0)
    value = price(contract, market, 0.2)
    assert 0 < value < 1e-15
    assert value == pytest.approx(integrated_price_relative(contract, market, 0.2), rel=1e-6)


def integrated_price_relative(contract: Contract, market: Market, volatility: float) -> float:
    """Tail integral on a dense grid, accurate relative to its own tiny size."""
    import numpy as np
    from scipy.integrate import simpson

    scale = volatility * math.sqrt(contract.expiry)
    kink = (math.log(contract.strike / market.spot) + 0.5 * scale**2) / scale
    z = np.linspace(kink - 5, kink, 20_001)
    payoff = contract.strike - market.spot * np.exp(-0.5 * scale**2 + scale * z)
    return float(simpson(payoff * np.exp(-0.5 * z * z) / math.sqrt(2 * math.pi), x=z))


def test_extreme_volatility_approaches_the_upper_bound():
    case = BY_NAME["B3"]
    for kind in KINDS:
        _, upper = price_bounds(case.contract(kind), case.market)
        assert price(case.contract(kind), case.market, 50.0) == pytest.approx(upper, abs=1e-9)


@pytest.mark.parametrize("volatility", [-0.1, math.nan, math.inf])
def test_invalid_volatility_is_rejected(volatility):
    with pytest.raises(InvalidInputError, match="volatility"):
        price(Contract(CALL, 100, 1), Market(100, 0.05), volatility)


def test_american_contracts_are_rejected():
    with pytest.raises(InvalidInputError, match="style"):
        price(Contract(PUT, 100, 1, AMERICAN), Market(100, 0.05), 0.2)


def test_unrepresentable_moneyness_is_reported():
    with pytest.raises(NumericalLimitError):
        price(Contract(CALL, 1e-300, 1), Market(1e300, 0.05), 0.2)
