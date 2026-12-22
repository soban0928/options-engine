import itertools
import math

import pytest

from optengine import Contract, InvalidInputError, Market
from optengine import black_scholes as bsm
from optengine.bounds import price_bounds
from optengine.implied_vol import SolverStatus, solve
from tests.reference import AMERICAN, BY_NAME, CALL, CASES, PUT, random_inputs

KINDS = [CALL, PUT]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_reference_prices_give_back_the_reference_volatility(case, kind):
    """Starts from the stored 12-decimal prices, not from the engine's own prices."""
    result = solve(case.contract(kind), case.market, case.value(kind))
    assert result.status is SolverStatus.CONVERGED
    # A rounding of 5e-13 in the stored price is worth 5e-13 / vega in volatility.
    assert result.volatility == pytest.approx(case.volatility, abs=1e-8)


@pytest.mark.parametrize("kind", KINDS)
def test_round_trip_across_all_inputs(kind):
    """2,700 contracts per kind. Every result is accurate, refused or warned about."""
    converged = refused = 0
    for ratio, t, vol, r, q in itertools.product(
        (0.5, 0.7, 0.9, 1.0, 1.1, 1.4),
        (0.02, 0.1, 0.5, 1.0, 3.0),
        (0.02, 0.05, 0.2, 0.5, 1.5),
        (-0.02, 0.0, 0.05),
        (-0.02, 0.0, 0.02, 0.06, 0.12, 0.2),
    ):
        contract, market = Contract(kind, 100 * ratio, t), Market(100, r, q)
        price = bsm.price(contract, market, vol)
        result = solve(contract, market, price)
        if result.status is SolverStatus.CONVERGED:
            converged += 1
            assert result.repricing_error == pytest.approx(0, abs=1e-10)
            if result.vega >= 1:
                assert result.volatility == pytest.approx(vol, abs=1e-8)
            if abs(result.volatility - vol) > 1e-3:
                assert result.warnings
        else:
            refused += 1
            assert result.volatility is None
            # Refused only when the price really has no measurable time value.
            assert result.status is SolverStatus.AT_LOWER_BOUND
            assert price - result.lower_bound < 1e-9
    assert converged > 1800
    assert refused > 100


def test_agrees_with_plain_bisection():
    contract, market = BY_NAME["B3"].contract(PUT), BY_NAME["B3"].market
    low, high = 0.01, 2.0
    for _ in range(60):
        middle = (low + high) / 2
        if bsm.price(contract, market, middle) < 12.0:
            low = middle
        else:
            high = middle
    assert solve(contract, market, 12.0).volatility == pytest.approx(low, abs=1e-10)


def test_deep_in_the_money_uses_the_small_time_value():
    """The call is worth about 30.87, but only 0.0002 of that depends on volatility."""
    contract, market = Contract(CALL, 70, 0.25), Market(100, 0.05)
    price = bsm.price(contract, market, 0.2)
    assert price - price_bounds(contract, market)[0] < 0.001
    result = solve(contract, market, price)
    assert result.volatility == pytest.approx(0.2, abs=1e-9)
    assert result.warnings  # accurate for an exact price, but not for a quoted one


def test_a_price_without_time_value_is_not_given_a_volatility():
    contract, market = Contract(CALL, 50, 0.1), Market(100, 0.05)
    result = solve(contract, market, bsm.price(contract, market, 0.2))
    assert result.status is SolverStatus.AT_LOWER_BOUND
    assert result.volatility is None


@pytest.mark.parametrize("kind", KINDS)
def test_prices_at_and_beyond_the_bounds(kind):
    contract, market = Contract(kind, 100, 1), Market(100, 0.05, 0.01)
    lower, upper = price_bounds(contract, market)
    if lower > 0:
        assert solve(contract, market, lower - 0.01).status is SolverStatus.BELOW_LOWER_BOUND
    assert solve(contract, market, lower).status is SolverStatus.AT_LOWER_BOUND
    assert solve(contract, market, upper).status is SolverStatus.AT_OR_ABOVE_UPPER_BOUND
    assert solve(contract, market, upper + 5).status is SolverStatus.AT_OR_ABOVE_UPPER_BOUND
    assert solve(contract, market, lower + 1).status is SolverStatus.CONVERGED


def test_solutions_outside_the_supported_range_are_reported():
    market = Market(100, 0.0)
    high = solve(Contract(CALL, 100, 0.01), market, bsm.price(Contract(CALL, 100, 0.01), market, 8))
    assert high.status is SolverStatus.OUTSIDE_SEARCH_RANGE
    assert "above" in high.message
    low = solve(Contract(CALL, 100, 1), market, bsm.price(Contract(CALL, 100, 1), market, 5e-5))
    assert low.status is SolverStatus.OUTSIDE_SEARCH_RANGE
    assert "below" in low.message


def test_expired_option():
    result = solve(Contract(CALL, 90, 0), Market(100, 0.05), 10)
    assert result.status is SolverStatus.EXPIRED


def test_sensitivity_predicts_the_effect_of_a_small_price_change():
    case = BY_NAME["B1"]
    contract = case.contract(CALL)
    base = solve(contract, case.market, case.call, price_uncertainty=0.01)
    moved = solve(contract, case.market, case.call + 0.01)
    assert moved.volatility - base.volatility == pytest.approx(
        base.volatility_uncertainty, rel=0.01
    )
    assert base.warnings == ()


def test_prices_rounded_to_a_cent():
    """The error stays within the reported sensitivity wherever there is no warning."""
    for strike in range(60, 150, 5):
        contract, market = Contract(CALL, strike, 0.5), Market(100, 0.03, 0.01)
        result = solve(contract, market, round(bsm.price(contract, market, 0.25), 2))
        if result.status is SolverStatus.CONVERGED and not result.warnings:
            assert abs(result.volatility - 0.25) <= result.volatility_uncertainty


def test_invalid_requests():
    market = Market(100, 0.05)
    with pytest.raises(InvalidInputError, match="style"):
        solve(Contract(PUT, 100, 1, AMERICAN), market, 6)
    for price in (-1, math.nan, math.inf):
        with pytest.raises(InvalidInputError, match="observed_price"):
            solve(Contract(PUT, 100, 1), market, price)
    with pytest.raises(InvalidInputError, match="price_uncertainty"):
        solve(Contract(PUT, 100, 1), market, 6, price_uncertainty=0)


@pytest.mark.parametrize(
    ("contract", "market", "true_volatility"),
    [
        (Contract(CALL, 50, 3), Market(100, -0.02, 0.06), 0.02),
        (Contract(PUT, 110, 0.5), Market(100, 0.0, 0.06), 0.02),
        (Contract(CALL, 90, 0.5), Market(100, 0.0, -0.02), 0.02),
    ],
)
def test_a_price_within_rounding_of_its_bound_is_warned_about(contract, market, true_volatility):
    """The slope at the solution looks healthy here, but a zero volatility fits as well."""
    rounded = round(bsm.price(contract, market, true_volatility), 2)
    result = solve(contract, market, rounded)
    assert abs(result.volatility - true_volatility) > 0.04
    assert 0.005 / result.vega < 0.01  # the slope alone would not warn
    assert result.volatility_uncertainty == pytest.approx(result.volatility)
    assert result.warnings


def test_reported_uncertainty_bounds_the_error_from_rounding():
    checked = 0
    for market, strike, expiry, volatility in random_inputs(400, seed=7):
        contract = Contract(CALL, strike, expiry)
        result = solve(contract, market, round(bsm.price(contract, market, volatility), 2))
        if result.volatility is not None:
            checked += 1
            assert abs(result.volatility - volatility) <= result.volatility_uncertainty + 1e-9
    assert checked > 100


def test_uncertainty_near_the_upper_bound_comes_from_the_higher_price():
    """Close to its upper bound a price barely rises, so the range is wider upwards."""
    contract, market = Contract(CALL, 100, 4), Market(100, 0.0)
    exact = bsm.price(contract, market, 4.0)
    result = solve(contract, market, exact)
    above = solve(contract, market, exact + 0.005)
    assert result.volatility_uncertainty == pytest.approx(above.volatility - 4.0, abs=1e-6)

    # If the higher price is out of range, no finite uncertainty can be stated.
    edge = solve(contract, market, bsm.price(contract, market, 4.9))
    assert edge.volatility_uncertainty == math.inf
    assert edge.warnings
