import pytest

from optengine import Contract, InvalidInputError, Market, binomial
from optengine import black_scholes as bsm
from optengine.scenarios import Shock, evaluate, profit_and_loss_grid
from tests.reference import AMERICAN, CALL, PUT, random_inputs

MARKET = Market(100, 0.05, 0.01)
CALL_100, PUT_100 = Contract(CALL, 100, 1), Contract(PUT, 100, 1)


def test_full_revaluation_applies_every_shock():
    shock = Shock(-0.10, 0.05, 0.01, 30 / 365)
    result = evaluate(PUT_100, MARKET, 0.2, 3, shock)
    expected = bsm.price(Contract(PUT, 100, 335 / 365), Market(90, 0.06, 0.01), 0.25)
    assert result.shocked_value == pytest.approx(3 * expected)
    assert result.base_value == pytest.approx(3 * bsm.price(PUT_100, MARKET, 0.2))
    assert result.profit_and_loss == pytest.approx(result.shocked_value - result.base_value)


def test_terms_and_residual_add_up_to_the_full_change():
    shock = Shock(-0.15, 0.08, -0.01, 0.01)
    for market, strike, expiry, volatility in random_inputs(100, seed=31):
        result = evaluate(Contract(CALL, strike, expiry), market, volatility, -7, shock)
        parts = result.attribution
        assert parts.estimate + parts.residual == pytest.approx(result.profit_and_loss, abs=1e-9)


@pytest.mark.parametrize(
    ("shock", "term"),
    [
        (Shock(volatility_change=1e-4), "vega"),
        (Shock(rate_change=1e-4), "rho"),
        (Shock(years_elapsed=1e-4), "theta"),
        (Shock(spot_change=1e-5), "delta"),
    ],
)
def test_a_small_single_shock_is_explained_by_its_own_greek(shock, term):
    result = evaluate(PUT_100, MARKET, 0.2, 1000, shock)
    assert getattr(result.attribution, term) == pytest.approx(result.profit_and_loss, rel=1e-3)


def test_residual_is_third_order_in_the_spot_move():
    residuals = [
        evaluate(CALL_100, MARKET, 0.2, 1, Shock(spot_change=x)).attribution.residual
        for x in (0.02, 0.01)
    ]
    assert residuals[0] / residuals[1] == pytest.approx(8, rel=0.05)


def test_the_estimate_fails_for_a_large_shock():
    """The documented example: S = K = 100, r = 5%, q = 0, with five days elapsed."""
    shock = Shock(-0.20, 0.20, 0.0, 5 / 365)
    result = evaluate(CALL_100, Market(100, 0.05), 0.2, 1, shock)
    assert result.profit_and_loss == pytest.approx(-2.97, abs=0.005)
    assert result.attribution.estimate == pytest.approx(-1.57, abs=0.005)
    assert result.attribution.residual == pytest.approx(-1.41, abs=0.005)


def test_no_shock_and_opposite_positions():
    nothing = evaluate(CALL_100, MARKET, 0.2, 5, Shock())
    assert nothing.profit_and_loss == 0
    assert nothing.attribution.residual == 0
    shock = Shock(0.1, -0.05)
    long, short = (evaluate(CALL_100, MARKET, 0.2, n, shock) for n in (4, -4))
    assert long.profit_and_loss == -short.profit_and_loss
    assert long.attribution.vega == -short.attribution.vega


def test_american_positions_are_revalued_on_the_tree_without_attribution():
    contract = Contract(PUT, 100, 1, AMERICAN)
    result = evaluate(contract, MARKET, 0.2, 1, Shock(-0.2), steps=200)
    expected = binomial.price(contract, Market(80, 0.05, 0.01), 0.2, 200)
    assert result.shocked_value == expected
    assert result.attribution is None
    assert "European options only" in result.warnings[0]


def test_tree_warnings_reach_the_scenario_result():
    contract, market = Contract(PUT, 109, 17.8, AMERICAN), Market(100, 0.074, 0.0909)
    result = evaluate(contract, market, 0.0826, 1, Shock(0.01), steps=1)
    assert "below the exact lower bound" in result.warnings[0]


def test_shock_to_expiry_uses_the_payoff():
    result = evaluate(CALL_100, MARKET, 0.2, 1, Shock(0.1, years_elapsed=1.0))
    assert result.shocked_value == pytest.approx(10)


def test_no_attribution_from_zero_volatility():
    result = evaluate(CALL_100, MARKET, 0.0, 1, Shock(0.1))
    assert result.attribution is None
    assert "No Greek attribution" in result.warnings[0]


@pytest.mark.parametrize("contract", [CALL_100, Contract(PUT, 100, 1, AMERICAN)])
def test_grid_matches_single_scenarios(contract):
    spots, vols = (-0.2, 0.0, 0.1), (-0.05, 0.0)
    grid = profit_and_loss_grid(contract, MARKET, 0.2, -2, spots, vols, steps=50)
    assert grid.shape == (2, 3)
    assert grid[1, 1] == 0
    single = evaluate(contract, MARKET, 0.2, -2, Shock(-0.2, -0.05), steps=50)
    assert grid[0, 0] == pytest.approx(single.profit_and_loss, abs=1e-12)


def test_invalid_scenarios():
    with pytest.raises(InvalidInputError, match="spot_change"):
        Shock(spot_change=-1.0)
    with pytest.raises(InvalidInputError, match="years_elapsed"):
        Shock(years_elapsed=-0.1)
    with pytest.raises(InvalidInputError, match="years_elapsed"):
        evaluate(CALL_100, MARKET, 0.2, 1, Shock(years_elapsed=1.1))
    with pytest.raises(InvalidInputError, match="volatility_change"):
        evaluate(CALL_100, MARKET, 0.2, 1, Shock(volatility_change=-0.3))
    for quantity in (0, 1.5, True):
        with pytest.raises(InvalidInputError, match="quantity"):
            evaluate(CALL_100, MARKET, 0.2, quantity, Shock())
