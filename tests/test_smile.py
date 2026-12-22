import math

import numpy as np
import pandas as pd
import pytest

from optengine import InvalidInputError, synthetic
from optengine.cli import main
from optengine.market_data import Instrument, Settlement, clean
from optengine.smile import (
    ForwardEstimationError,
    ForwardProblem,
    build_smiles,
    estimate_forward,
)
from tests.reference import CALL

RATE, YIELD = synthetic.RATE, synthetic.DIVIDEND_YIELD


@pytest.fixture(scope="module")
def spx():
    return clean(synthetic.chain(Instrument.SPX))


@pytest.fixture(scope="module")
def spy():
    return clean(synthetic.chain(Instrument.SPY))


def group(chain, root="SPX", expiry="2027-09-17"):
    quotes = chain.quotes
    return quotes[(quotes["root"] == root) & (quotes["expiry"] == expiry)].copy()


def forward_of(quotes, rate=RATE):
    return estimate_forward(quotes, 5000.0, rate, quotes["years"].iloc[0])


def volatility_errors(smile, instrument):
    forward = synthetic.true_forward(instrument, smile.years)
    truth = [synthetic.true_volatility(k, forward, smile.years) for k in smile.points["strike"]]
    return smile.points["volatility"].astype(float) - np.array(truth)


# --- forward -------------------------------------------------------------------------------


def test_forward_is_recovered_from_parity(spx):
    quotes = group(spx)
    estimate = forward_of(quotes)
    truth = synthetic.true_forward(Instrument.SPX, quotes["years"].iloc[0])
    # Each midpoint is within half a tick (0.025) of its model price.
    assert estimate.forward == pytest.approx(truth, abs=0.06)
    assert estimate.pairs == 11  # strikes 4750 to 5250, both edges included
    assert estimate.consistent_share == 1
    assert estimate.parity_rate == pytest.approx(RATE, abs=0.001)


def test_forward_resists_two_bad_quotes(spx):
    quotes = group(spx)
    clean_forward = forward_of(quotes).forward
    bad = quotes["strike"].isin([4900.0, 5100.0]) & (quotes["kind"] == "call")
    quotes.loc[bad, "mid"] += 80
    estimate = forward_of(quotes)
    assert estimate.forward == pytest.approx(clean_forward, abs=0.1)
    assert estimate.consistent_share == pytest.approx(9 / 11)


def test_forward_uses_matching_strikes_only(spx):
    quotes = group(spx)
    calls_even = (quotes["kind"] == "call") & (quotes["strike"] % 100 == 0)
    puts_odd = (quotes["kind"] == "put") & (quotes["strike"] % 100 == 50)
    with pytest.raises(ForwardEstimationError, match="0 call-put pairs") as caught:
        forward_of(quotes[calls_even | puts_odd])
    assert caught.value.problem is ForwardProblem.INSUFFICIENT


def test_forward_needs_five_pairs(spx):
    quotes = group(spx)
    assert forward_of(quotes[quotes["strike"].between(4900, 5100)]).pairs == 5
    with pytest.raises(ForwardEstimationError):
        forward_of(quotes[quotes["strike"].between(4950, 5100)])


def test_forward_refuses_inconsistent_quotes(spx):
    quotes = group(spx)
    calls = quotes["kind"] == "call"
    quotes.loc[calls, "mid"] += np.where(np.arange(calls.sum()) % 2, 25.0, -25.0)
    with pytest.raises(ForwardEstimationError, match="agree on one forward") as caught:
        forward_of(quotes)
    assert caught.value.problem is ForwardProblem.INCONSISTENT


def test_a_badly_wrong_rate_is_noticed(spx):
    """With a wrong rate the pair forwards drift with the strike."""
    with pytest.raises(ForwardEstimationError, match="rate may be wrong"):
        forward_of(group(spx), rate=RATE + 0.04)


def test_forward_never_mixes_settlements(spx):
    both = pd.concat([group(spx, "SPX", "2027-01-15"), group(spx, "SPXW", "2027-01-15")])
    with pytest.raises(InvalidInputError, match="single root"):
        forward_of(both)


# --- smiles --------------------------------------------------------------------------------


def test_spx_smile_recovers_the_known_volatilities(spx):
    result = build_smiles(spx, RATE)
    assert result.failures == ()
    assert [(s.root, str(s.expiry)) for s in result.smiles] == [
        ("SPX", "2027-01-15"),
        ("SPXW", "2027-01-15"),
        ("SPX", "2027-03-19"),
        ("SPXW", "2027-03-19"),
        ("SPX", "2027-09-17"),
    ]
    for smile in result.smiles:
        errors = volatility_errors(smile, Instrument.SPX).abs()
        assert len(errors) >= 20
        assert (smile.points["status"] == "converged").all()
        # The half-spread bounds the midpoint error, so it bounds the volatility error too.
        assert (errors <= smile.points["volatility_uncertainty"]).all()
        assert errors.max() < 0.002
        assert smile.warnings == ()


def test_am_and_pm_series_stay_separate(spx):
    january = [s for s in build_smiles(spx, RATE).smiles if str(s.expiry) == "2027-01-15"]
    assert [s.settlement for s in january] == [Settlement.AM, Settlement.PM]
    assert january[1].years - january[0].years == pytest.approx(6.5 / 24 / 365)


def test_smile_uses_out_of_the_money_quotes(spx):
    for smile in build_smiles(spx, RATE).smiles:
        puts = smile.points[smile.points["kind"] == "put"]
        calls = smile.points[smile.points["kind"] == "call"]
        assert (puts["moneyness"] < 1).all()
        assert (calls["moneyness"] >= 1).all()
        assert smile.points["strike"].is_unique


def test_a_stale_index_level_does_not_move_the_spx_smile():
    """Only the parity forward enters, so a delayed spot changes no volatility."""
    from dataclasses import replace

    chain = synthetic.chain(Instrument.SPX)
    fresh = build_smiles(clean(chain), RATE).smiles[-1].points.set_index("strike")["volatility"]
    stale = build_smiles(clean(replace(chain, spot=4995.0)), RATE).smiles[-1]
    points = stale.points.set_index("strike")["volatility"]
    shared = points.index.intersection(fresh.index)
    assert len(shared) > 35
    np.testing.assert_allclose(points[shared], fresh[shared], atol=1e-5)


def test_spy_is_labelled_and_biased_upwards(spy):
    """The synthetic SPY prices are American, so the European model must overstate them."""
    result = build_smiles(spy, RATE, YIELD)
    longest = result.smiles[-1]
    errors = volatility_errors(longest, Instrument.SPY)
    assert "European approximation" in longest.warnings[0]
    assert (errors >= -longest.points["volatility_uncertainty"]).all()
    assert errors.max() > 0.004
    assert longest.points["early_exercise_premium"].max() > 0.5
    # The bias is largest where early exercise is worth most.
    worst = longest.points.loc[errors.idxmax()]
    assert worst["kind"] == "put"


def test_dividend_yield_rules(spx, spy):
    with pytest.raises(InvalidInputError, match="required for SPY"):
        build_smiles(spy, RATE)
    with pytest.raises(InvalidInputError, match="must be omitted"):
        build_smiles(spx, RATE, 0.01)


def test_one_bad_expiry_does_not_stop_the_others():
    from dataclasses import replace

    chain = synthetic.chain(Instrument.SPX)
    quotes = chain.quotes
    keep = ~quotes["contractSymbol"].str.contains("SPX270319P")
    result = build_smiles(clean(replace(chain, quotes=quotes[keep])), RATE)
    assert len(result.smiles) == 4
    assert [(f.root, str(f.expiry)) for f in result.failures] == [("SPX", "2027-03-19")]


def test_premium_is_omitted_when_the_tree_cannot_price(spy):
    """One day from expiry at a tiny volatility the 200-step tree has no valid probability."""
    from optengine import Contract, OptionKind
    from optengine.smile import _early_exercise_premium

    contract = Contract(OptionKind.PUT, 500, 5)
    assert _early_exercise_premium(contract, 500, 500 * math.exp(0.2), 0.04, 0.002) is None


def test_synthetic_prices_contain_no_strike_arbitrage():
    """Call prices must fall with strike and be convex, or the example is not a valid market."""
    for expiry in (24 / 365, 87 / 365, 0.75):
        strikes = np.array(synthetic.STRIKE_RATIOS) * 5000
        calls = np.array([synthetic.model_price(Instrument.SPX, CALL, k, expiry) for k in strikes])
        assert (np.diff(calls) < 0).all()
        assert (np.diff(calls, 2) > 0).all()


def test_synthetic_chain_says_so(spx):
    assert spx.snapshot.is_synthetic
    assert "not market data" in spx.snapshot.source


# --- command line ---------------------------------------------------------------------------


@pytest.mark.parametrize("instrument", ["SPX", "SPY"])
def test_cli_synthetic_smile(instrument, capsys):
    assert main(["smile", instrument]) == 0
    output = capsys.readouterr().out
    assert "Synthetic example, not market data" in output
    assert ("European approximation" in output) == (instrument == "SPY")


def test_cli_csv(tmp_path, capsys):
    path = tmp_path / "quotes.csv"
    quotes = synthetic.chain(Instrument.SPX).quotes.drop(columns="quoteTime")
    quotes[~quotes["contractSymbol"].str.contains("SPXW270319P")].to_csv(path, index=False)
    arguments = ["smile", "SPX", "--csv", str(path), "--spot", "5000", "--rate", "0.04"]
    assert main([*arguments, "--as-of", "2026-12-22T15:00:00+00:00"]) == 0
    output = capsys.readouterr().out
    assert "CSV file quotes.csv" in output
    assert "Quote times: not supplied by the source" in output
    assert "SPXW 2027-03-19: no smile" in output

    assert main(arguments) == 2
    assert "as_of: is required" in capsys.readouterr().err
