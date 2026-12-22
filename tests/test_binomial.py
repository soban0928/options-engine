import math
from functools import cache

import numpy as np
import pytest

from optengine import Contract, InvalidInputError, Market, NumericalLimitError
from optengine import black_scholes as bsm
from optengine.binomial import minimum_steps, price
from optengine.bounds import price_bounds, zero_volatility_price
from optengine.validation.finite_difference import american_price
from tests.reference import (
    AMERICAN,
    AMERICAN_CASES,
    BY_NAME,
    CALL,
    CASES,
    EUROPEAN,
    PUT,
    random_inputs,
)

KINDS = [CALL, PUT]
STYLES = [EUROPEAN, AMERICAN]


def recursive_tree(contract, market, volatility, steps):
    """A second implementation: textbook recursion over (step, up-moves), no arrays."""
    dt = contract.expiry / steps
    up = math.exp(volatility * math.sqrt(dt))
    down = 1 / up
    p = (math.exp((market.rate - market.dividend_yield) * dt) - down) / (up - down)

    @cache
    def node(step, ups):
        spot = market.spot * up**ups * down ** (step - ups)
        exercise = max(contract.sign * (spot - contract.strike), 0)
        if step == steps:
            return exercise
        wait = p * node(step + 1, ups + 1) + (1 - p) * node(step + 1, ups)
        wait *= math.exp(-market.rate * dt)
        return max(wait, exercise) if contract.style is AMERICAN else wait

    return node(0, 0)


# --- correctness of the recursion -----------------------------------------------------


def test_two_step_american_put_by_hand():
    """S = K = 100, T = 1, r = 5%, q = 0, sigma = 20%, with every node written out."""
    u = math.exp(0.2 * math.sqrt(0.5))  # 1.151910
    d = 1 / u  # 0.868123
    p = (math.exp(0.025) - d) / (u - d)  # 0.553908
    df = math.exp(-0.025)
    # Expiry: up-up pays 0; up-down returns to 100 and pays 0; down-down pays 100 - 75.36.
    down_down = 100 - 100 * d * d
    # Down node: waiting is worth about 10.72, exercising 13.19, so exercise.
    waiting = df * (1 - p) * down_down
    exercising = 100 - 100 * d
    assert exercising > waiting
    today = df * (1 - p) * exercising

    put = Contract(PUT, 100, 1, AMERICAN)
    assert price(put, Market(100, 0.05), 0.2, 2) == pytest.approx(today, abs=1e-12)
    european = df * df * (1 - p) ** 2 * down_down
    assert price(Contract(PUT, 100, 1), Market(100, 0.05), 0.2, 2) == pytest.approx(european)


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("steps", [1, 2, 3, 10, 25])
def test_matches_a_recursive_implementation(kind, style, steps):
    for case in CASES:
        contract = case.contract(kind, style)
        expected = recursive_tree(contract, case.market, case.volatility, steps)
        found = price(contract, case.market, case.volatility, steps)
        assert found == pytest.approx(expected, abs=1e-10)


# --- European convergence ---------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_european_error_is_bounded_by_a_constant_over_n(case, kind):
    """The error oscillates with N, so its envelope is tested, not a steady decrease."""
    for steps in (50, 51, 100, 123, 200, 201, 499, 500, 501, 1000, 1001, 2000):
        found = price(case.contract(kind), case.market, case.volatility, steps)
        assert steps * abs(found - case.value(kind)) <= 5


def test_at_the_money_convergence_is_first_order_for_even_and_odd_steps():
    case = BY_NAME["B1"]
    for offset in (0, 1):
        steps = np.array([50, 100, 200, 400, 800, 1600]) + offset
        errors = [
            abs(price(case.contract(CALL), case.market, case.volatility, int(n)) - case.call)
            for n in steps
        ]
        slope = np.polyfit(np.log(steps), np.log(errors), 1)[0]
        assert slope == pytest.approx(-1, abs=0.05)


@pytest.mark.parametrize("kind", KINDS)
def test_500_steps_are_within_two_cents_on_random_contracts(kind):
    for market, strike, expiry, volatility in random_inputs(100, seed=21):
        contract = Contract(kind, strike, expiry)
        exact = bsm.price(contract, market, volatility)
        # The error grows with the total volatility, so it is scaled by it.
        allowed = 0.02 * max(1.0, 2 * volatility * math.sqrt(expiry))
        assert price(contract, market, volatility, 500) == pytest.approx(exact, abs=allowed)


def test_european_tree_satisfies_parity_exactly():
    for market, strike, expiry, volatility in random_inputs(50, seed=22):
        call = price(Contract(CALL, strike, expiry), market, volatility, 200)
        put = price(Contract(PUT, strike, expiry), market, volatility, 200)
        q, r = market.dividend_yield, market.rate
        expected = market.spot * math.exp(-q * expiry) - strike * math.exp(-r * expiry)
        assert call - put == pytest.approx(expected, abs=1e-9)


# --- American exercise -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("contract", "market", "volatility"),
    [pytest.param(*case[1:], id=case[0]) for case in AMERICAN_CASES],
)
def test_american_price_agrees_with_a_finite_difference_solution(contract, market, volatility):
    """An independent algorithm. Its own error is a few tenths of a cent."""
    expected = american_price(contract, market, volatility)
    assert price(contract, market, volatility, 2000) == pytest.approx(expected, abs=0.005)
    assert price(contract, market, volatility, 500) == pytest.approx(expected, abs=0.01)


def test_american_value_is_at_least_european_and_immediate_exercise():
    for market, strike, expiry, volatility in random_inputs(150, seed=23):
        for kind in KINDS:
            european = price(Contract(kind, strike, expiry), market, volatility, 150)
            contract = Contract(kind, strike, expiry, AMERICAN)
            american = price(contract, market, volatility, 150)
            assert american >= european - 1e-12
            assert american >= contract.sign * (market.spot - strike)
            assert american <= price_bounds(contract, market)[1] + 1e-9


@pytest.mark.parametrize(
    ("kind", "rate", "dividend_yield"),
    [(CALL, 0.05, 0.0), (CALL, 0.0, 0.0), (CALL, 0.05, -0.03), (PUT, -0.02, 0.0), (PUT, 0.0, 0.03)],
)
def test_no_early_exercise_value_when_waiting_is_free(kind, rate, dividend_yield):
    """Calls with q <= 0 and r >= 0, and puts with r <= 0 and q >= 0."""
    market = Market(100, rate, dividend_yield)
    for strike in (70, 100, 130):
        european = price(Contract(kind, strike, 1), market, 0.2, 300)
        american = price(Contract(kind, strike, 1, AMERICAN), market, 0.2, 300)
        assert american == pytest.approx(european, abs=1e-10)


@pytest.mark.parametrize(
    ("kind", "rate", "dividend_yield"),
    [(PUT, 0.05, 0.0), (CALL, 0.03, 0.06), (CALL, -0.01, 0.0), (PUT, 0.0, -0.03)],
)
def test_early_exercise_has_value_when_waiting_costs(kind, rate, dividend_yield):
    """The third case: a call without dividends, but with a negative rate."""
    market = Market(100, rate, dividend_yield)
    european = price(Contract(kind, 100, 1), market, 0.2, 500)
    american = price(Contract(kind, 100, 1, AMERICAN), market, 0.2, 500)
    assert american > european + 0.01


def test_deep_in_the_money_put_is_exercised_today():
    """Exercise must also be checked at the root of the tree."""
    put = Contract(PUT, 200, 1, AMERICAN)
    assert price(put, Market(100, 0.10), 0.2, 500) == 100


def test_american_put_call_symmetry():
    """Call(S, K, r, q) = Put(K, S, q, r): swapping the two assets."""
    for market, strike, expiry, volatility in random_inputs(50, seed=24):
        call = price(Contract(CALL, strike, expiry, AMERICAN), market, volatility, 300)
        swapped = Market(strike, market.dividend_yield, market.rate)
        put = price(Contract(PUT, market.spot, expiry, AMERICAN), swapped, volatility, 300)
        assert call == pytest.approx(put, abs=1e-9)


def test_american_put_call_inequality():
    for market, k, t, volatility in random_inputs(100, seed=25):
        s, r, q = market.spot, abs(market.rate), abs(market.dividend_yield)
        positive = Market(s, r, q)
        call = price(Contract(CALL, k, t, AMERICAN), positive, volatility, 200)
        put = price(Contract(PUT, k, t, AMERICAN), positive, volatility, 200)
        assert s * math.exp(-q * t) - k - 1e-9 <= call - put <= s - k * math.exp(-r * t) + 1e-9


# --- limits and refusals ---------------------------------------------------------------


@pytest.mark.parametrize("style", STYLES)
def test_expiry_and_zero_volatility_use_exact_values(style):
    market = Market(100, 0.05, 0.02)
    assert price(Contract(PUT, 110, 0, style), market, 0.2) == 10
    contract = Contract(PUT, 110, 1, style)
    assert price(contract, market, 0.0) == zero_volatility_price(contract, market)


def test_low_volatility_tree_approaches_the_interior_exercise_value():
    """The worked example worth 25 at zero volatility."""
    call = Contract(CALL, 100, 30, AMERICAN)
    assert price(call, Market(100, 0.08, 0.04), 0.005, 2000) == pytest.approx(25, abs=0.05)


def test_invalid_probability_is_refused_with_the_minimum_step_count():
    call, market = Contract(CALL, 100, 1), Market(100, 0.10)
    with pytest.raises(NumericalLimitError, match="at least 101 steps"):
        price(call, market, 0.01, 50)
    with pytest.raises(NumericalLimitError, match="at least 101 steps"):
        price(call, market, 0.01, 100)  # exactly p = 1
    exact = bsm.price(call, market, 0.01)
    assert price(call, market, 0.01, 101) == pytest.approx(exact, abs=1e-6)


def test_minimum_steps_applies_to_negative_carry_too():
    assert minimum_steps(1.0, Market(100, -0.10), 0.01) == 101
    assert minimum_steps(1.0, Market(100, 0.05), 0.2) == 1
    with pytest.raises(NumericalLimitError, match="at least 101 steps"):
        price(Contract(PUT, 100, 1), Market(100, -0.10), 0.01, 99)


def test_suggested_minimum_always_works():
    for market, strike, expiry, _ in random_inputs(200, seed=26):
        needed = minimum_steps(expiry, market, 0.01)
        assert price(Contract(CALL, strike, expiry), market, 0.01, needed) >= 0


def test_overflow_is_refused():
    with pytest.raises(NumericalLimitError, match="too large"):
        price(Contract(CALL, 100, 30), Market(100, 0.05), 5.0, 5000)
    with pytest.raises(NumericalLimitError, match="too small"):
        price(Contract(CALL, 100, 1), Market(100, 0.05), 1e-200, 500)


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("expiry, volatility", [(1e-320 / 365, 0.2), (1e-200, 1e-223)])
def test_a_time_step_too_small_to_represent_is_refused(style, expiry, volatility):
    # One case underflows in expiry / steps, the other in volatility * sqrt(dt).
    contract = Contract(CALL, 100, expiry, style)
    with pytest.raises(NumericalLimitError, match="too small for a binomial tree"):
        price(contract, Market(100, 0.05), volatility, 500)


@pytest.mark.parametrize("style", STYLES)
def test_very_small_expiries_that_can_be_represented_still_price(style):
    for expiry in (1e-300, 1e-100, 1e-20):
        value = price(Contract(PUT, 105, expiry, style), Market(100, 0.05), 0.2, 500)
        assert value == pytest.approx(5.0, abs=1e-8)


@pytest.mark.parametrize("steps", [0, -1, 10.0, True])
def test_invalid_steps(steps):
    with pytest.raises(InvalidInputError, match="steps"):
        price(Contract(CALL, 100, 1), Market(100, 0.05), 0.2, steps)


def test_invalid_volatility():
    with pytest.raises(InvalidInputError, match="volatility"):
        price(Contract(CALL, 100, 1), Market(100, 0.05), -0.2)
