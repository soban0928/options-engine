import math

import pytest

from optengine import Contract, InvalidInputError, Market, NumericalLimitError
from optengine.black_scholes import UndefinedGreeksError, greeks, price
from tests.reference import AMERICAN, BY_NAME, CALL, CASES, PUT, random_inputs

KINDS = [CALL, PUT]


def finite_differences(contract, market, volatility):
    """Central differences of the price, independent of the Greek formulas.

    Steps balance truncation error, about h^2, against rounding error, about eps/h for a
    first derivative and eps/h^2 for Gamma, which therefore needs a larger step.
    """
    s, r, q = market.spot, market.rate, market.dividend_yield
    k, t = contract.strike, contract.expiry

    def value(spot=s, rate=r, expiry=t, vol=volatility):
        return price(Contract(contract.kind, k, expiry), Market(spot, rate, q), vol)

    h, ds, dg = 1e-4, 1e-4 * s, 1e-3 * s
    return {
        "delta": (value(spot=s + ds) - value(spot=s - ds)) / (2 * ds),
        "gamma": (value(spot=s + dg) - 2 * value() + value(spot=s - dg)) / dg**2,
        "vega": (value(vol=volatility + h) - value(vol=volatility - h)) / (2 * h),
        "theta": -(value(expiry=t + h) - value(expiry=t - h)) / (2 * h),
        "rho": (value(rate=r + h) - value(rate=r - h)) / (2 * h),
    }


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_greeks_match_finite_differences(case, kind):
    result = greeks(case.contract(kind), case.market, case.volatility)
    expected = finite_differences(case.contract(kind), case.market, case.volatility)
    for name, value in expected.items():
        assert getattr(result, name) == pytest.approx(value, abs=1e-5), name


def test_greeks_match_finite_differences_with_negative_rate_and_yield():
    contract, market = Contract(PUT, 95, 1.5), Market(100, -0.02, -0.03)
    result = greeks(contract, market, 0.3)
    for name, value in finite_differences(contract, market, 0.3).items():
        assert getattr(result, name) == pytest.approx(value, abs=1e-5), name


@pytest.mark.parametrize("kind", KINDS)
def test_greeks_satisfy_the_pricing_equation(kind):
    """Theta + 1/2 sigma^2 S^2 Gamma + (r - q) S Delta - r V = 0."""
    for market, strike, expiry, volatility in random_inputs(500, seed=6):
        contract = Contract(kind, strike, expiry)
        g = greeks(contract, market, volatility)
        s, r, q = market.spot, market.rate, market.dividend_yield
        residual = (
            g.theta
            + 0.5 * volatility**2 * s**2 * g.gamma
            + (r - q) * s * g.delta
            - r * price(contract, market, volatility)
        )
        assert residual == pytest.approx(0, abs=1e-11)


def test_call_and_put_greeks_are_linked_by_parity():
    """Differentiating C - P = S exp(-qT) - K exp(-rT)."""
    for market, k, t, volatility in random_inputs(200, seed=7):
        call = greeks(Contract(CALL, k, t), market, volatility)
        put = greeks(Contract(PUT, k, t), market, volatility)
        r, q = market.rate, market.dividend_yield
        spot_value, strike_value = market.spot * math.exp(-q * t), k * math.exp(-r * t)
        assert call.delta - put.delta == pytest.approx(math.exp(-q * t), abs=1e-12)
        assert call.gamma == put.gamma
        assert call.vega == put.vega
        assert call.theta - put.theta == pytest.approx(q * spot_value - r * strike_value, abs=1e-10)
        assert call.rho - put.rho == pytest.approx(t * strike_value, abs=1e-10)


def test_signs():
    for market, strike, expiry, volatility in random_inputs(200, seed=8):
        call = greeks(Contract(CALL, strike, expiry), market, volatility)
        put = greeks(Contract(PUT, strike, expiry), market, volatility)
        limit = math.exp(-market.dividend_yield * expiry)
        assert 0 <= call.delta <= limit
        assert -limit <= put.delta <= 0
        assert call.gamma > 0
        assert call.vega > 0
        assert call.rho >= 0 >= put.rho


def test_theta_is_usually_negative_but_not_always():
    assert greeks(Contract(PUT, 100, 1), Market(100, 0.05), 0.2).theta < 0
    deep_put = greeks(Contract(PUT, 150, 1), Market(100, 0.08), 0.2)
    assert deep_put.theta == pytest.approx(9.3688, abs=1e-4)


def test_reporting_units():
    case = BY_NAME["B1"]
    raw = greeks(case.contract(CALL), case.market, case.volatility)
    shown = raw.to_reporting_units()
    assert (shown.delta, shown.gamma) == (raw.delta, raw.gamma)
    # One volatility point, one day and one rate point, each compared with a repricing.
    base = price(case.contract(CALL), case.market, 0.20)
    vol_up = price(case.contract(CALL), case.market, 0.21) - base
    day_later = price(Contract(CALL, 100, 1 - 1 / 365), case.market, 0.20) - base
    rate_up = price(case.contract(CALL), Market(100, 0.06), 0.20) - base
    assert shown.vega_per_point == pytest.approx(vol_up, rel=0.01)
    assert shown.theta_per_day == pytest.approx(day_later, rel=0.01)
    assert shown.rho_per_point == pytest.approx(rate_up, rel=0.02)


@pytest.mark.parametrize(("expiry", "volatility"), [(0, 0.2), (1, 0), (0, 0)])
def test_greeks_are_refused_at_expiry_and_zero_volatility(expiry, volatility):
    with pytest.raises(UndefinedGreeksError, match="above zero"):
        greeks(Contract(CALL, 100, expiry), Market(100, 0.05), volatility)


def test_overflowing_gamma_is_reported_not_returned_as_infinity():
    with pytest.raises(NumericalLimitError):
        greeks(Contract(CALL, 1e-200, 1), Market(1e-200, 0.0), 1e-200)


def test_american_contracts_are_rejected():
    with pytest.raises(InvalidInputError, match="style"):
        greeks(Contract(CALL, 100, 1, AMERICAN), Market(100, 0.05), 0.2)
