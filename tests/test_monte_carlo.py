"""Seeds are fixed, so every outcome is repeatable for given library versions.

No random value is stored: NumPy may change its random streams between versions, and the
two supported Python versions already install different NumPy releases.
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from optengine import Contract, InvalidInputError, Market, NumericalLimitError
from optengine import black_scholes as bsm
from optengine.monte_carlo import _discounted_payoffs, price
from tests.reference import AMERICAN, BY_NAME, CALL, CASES, PUT

B1 = BY_NAME["B1"]
KINDS = [CALL, PUT]
METHODS = [pytest.param(False, id="plain"), pytest.param(True, id="antithetic")]


def simulate(case, kind, **options):
    return price(case.contract(kind), case.market, case.volatility, **options)


@pytest.mark.parametrize("antithetic", METHODS)
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_100_000_paths_agree_with_the_formula(case, kind, antithetic):
    """Within 4 standard errors: a correct estimator fails about once in 16,000 seeds."""
    result = simulate(case, kind, seed=2026, paths=100_000, antithetic=antithetic)
    assert result.paths == 100_000
    assert abs(result.price - case.value(kind)) <= 4 * result.standard_error


@pytest.mark.parametrize("antithetic", METHODS)
def test_interval_coverage(antithetic):
    """About 95% of 95% intervals should contain the price.

    With 2,000 intervals the coverage itself has a standard error of about 0.5 points,
    so 93% to 97% allows roughly four of them.
    """
    hits = 0
    for seed in range(2000):
        result = simulate(B1, CALL, seed=seed, paths=10_000, antithetic=antithetic)
        low, high = result.confidence_interval
        hits += low <= B1.call <= high
    assert 0.93 <= hits / 2000 <= 0.97


@pytest.mark.parametrize("antithetic", METHODS)
def test_reported_standard_error_matches_the_actual_spread(antithetic):
    results = [
        simulate(B1, CALL, seed=seed, paths=10_000, antithetic=antithetic)
        for seed in range(10_000, 11_000)
    ]
    spread = np.std([r.price for r in results], ddof=1)
    reported = np.mean([r.standard_error for r in results])
    # The spread of 1,000 estimates has a relative error of about 2%.
    assert spread == pytest.approx(reported, rel=0.10)


def test_discounted_terminal_spot_is_a_martingale():
    """E[exp(-rT) S_T] = S exp(-qT). A missing -sigma^2/2 would shift it by 13% here."""
    case = BY_NAME["B4"]
    almost_free = Contract(CALL, 1e-12, case.expiry)  # pays S_T
    result = price(almost_free, case.market, case.volatility, seed=5, paths=200_000)
    expected = 100 * math.exp(-0.06 * 2)
    assert abs(result.price - expected) <= 4 * result.standard_error
    assert result.standard_error < 0.2


@pytest.mark.parametrize("antithetic", METHODS)
def test_standard_error_falls_with_the_square_root_of_paths(antithetic):
    small = simulate(B1, CALL, seed=1, paths=20_000, antithetic=antithetic)
    large = simulate(B1, CALL, seed=1, paths=320_000, antithetic=antithetic)
    assert small.standard_error / large.standard_error == pytest.approx(4, rel=0.05)


def variance_ratio(contract, market, volatility):
    """Plain over antithetic variance at the same number of payoff evaluations."""
    plain = price(contract, market, volatility, seed=3, paths=400_000)
    paired = price(contract, market, volatility, seed=4, paths=400_000, antithetic=True)
    assert plain.paths == paired.paths
    return (plain.standard_error / paired.standard_error) ** 2


def test_antithetic_variance_reduction_depends_on_moneyness():
    market = Market(100, 0.05)
    assert variance_ratio(Contract(CALL, 60, 1), market, 0.2) > 15
    assert 1.8 < variance_ratio(Contract(CALL, 100, 1), market, 0.2) < 2.2
    # Far out of the money there is almost nothing to gain.
    assert variance_ratio(Contract(CALL, 150, 1), market, 0.2) == pytest.approx(1, abs=0.15)


def test_antithetic_estimate_is_the_mean_over_z_and_minus_z():
    result = simulate(B1, CALL, seed=9, paths=1000, antithetic=True)
    draws = np.random.default_rng(9).standard_normal(500)
    both = np.concatenate([draws, -draws])
    payoffs = _discounted_payoffs(B1.contract(CALL), B1.market, 0.2, both)
    assert result.price == pytest.approx(payoffs.mean(), rel=1e-12)
    assert result.positive_payoffs == np.count_nonzero(payoffs)


def test_seeds_control_the_result():
    first = simulate(B1, CALL, seed=1, paths=5000)
    assert simulate(B1, CALL, seed=1, paths=5000) == first
    assert simulate(B1, CALL, seed=2, paths=5000).price != first.price
    assert first.seed == 1


def test_wider_confidence_gives_a_wider_interval():
    narrow = simulate(B1, CALL, seed=1, paths=5000, confidence=0.90)
    wide = simulate(B1, CALL, seed=1, paths=5000, confidence=0.99)
    assert wide.price == narrow.price
    low, high = narrow.confidence_interval
    assert (high - low) / 2 == pytest.approx(1.6448536 * narrow.standard_error)
    assert wide.confidence_interval[0] < low < high < wide.confidence_interval[1]


def test_no_positive_payoff_gives_a_warning_and_no_interval():
    """The true price is about 5e-12. Zero with a zero-width interval would mislead."""
    contract, market = Contract(CALL, 200, 0.25), Market(100, 0.01)
    assert bsm.price(contract, market, 0.2) > 0
    for antithetic in (False, True):
        result = price(contract, market, 0.2, seed=1, antithetic=antithetic)
        assert result.price == 0
        assert result.standard_error is None
        assert result.confidence_interval is None
        assert "None of the 100000 payoffs" in result.warnings[0]


def test_few_positive_payoffs_give_a_warning():
    contract, market = Contract(CALL, 140, 0.25), Market(100, 0.01)
    result = price(contract, market, 0.2, seed=1, paths=100_000)
    assert 0 < result.positive_payoffs < 100
    assert "unreliable" in result.warnings[0]


def test_ordinary_simulations_have_no_warnings():
    for kind in KINDS:
        assert simulate(B1, kind, seed=1).warnings == ()


def test_dominant_rare_payoffs_give_a_warning_for_calls_only():
    """At a total volatility of 3 the call's standard error really is too small."""
    contract, market = Contract(CALL, 100, 1), Market(100, 0.0)
    exact = bsm.price(contract, market, 3.0)
    results = [price(contract, market, 3.0, seed=s, paths=10_000) for s in range(300)]
    assert all("very large payoffs" in r.warnings[0] for r in results)
    covered = sum(r.confidence_interval[0] <= exact <= r.confidence_interval[1] for r in results)
    assert covered / 300 < 0.85
    assert price(replace(contract, kind=PUT), market, 3.0, seed=1).warnings == ()


@pytest.mark.parametrize(("expiry", "volatility"), [(0, 0.2), (1, 0.0)])
def test_certain_outcomes_are_exact(expiry, volatility):
    contract, market = Contract(CALL, 90, expiry), Market(100, 0.05)
    result = price(contract, market, volatility, seed=1)
    exact = bsm.price(contract, market, volatility)
    assert result.price == exact
    assert result.standard_error == 0
    assert result.confidence_interval == (exact, exact)
    assert result.paths == 0
    assert "certain" in result.warnings[0]


@pytest.mark.parametrize(
    ("options", "field"),
    [
        ({"seed": -1}, "seed"),
        ({"seed": 1.5}, "seed"),
        ({"seed": 1, "paths": 1}, "paths"),
        ({"seed": 1, "paths": 1001, "antithetic": True}, "paths"),
        ({"seed": 1, "paths": 2, "antithetic": True}, "paths"),
        ({"seed": 1, "confidence": 1.0}, "confidence"),
        ({"seed": 1, "confidence": 95}, "confidence"),
    ],
)
def test_invalid_options(options, field):
    with pytest.raises(InvalidInputError, match=field):
        simulate(B1, CALL, **options)


def test_seed_is_required():
    with pytest.raises(TypeError, match="seed"):
        price(B1.contract(CALL), B1.market, 0.2)


def test_american_contracts_are_rejected():
    with pytest.raises(InvalidInputError, match="style"):
        price(Contract(PUT, 100, 1, AMERICAN), Market(100, 0.05), 0.2, seed=1)


def test_overflow_is_reported():
    with pytest.raises(NumericalLimitError, match="simulated spot"):
        price(Contract(CALL, 100, 1), Market(1e304, 0.0), 1.0, seed=1)
    # The payoff itself fits here, but its square does not.
    with pytest.raises(NumericalLimitError, match="variance"):
        price(Contract(PUT, 1e200, 1), Market(100, 0.0), 0.2, seed=1)
