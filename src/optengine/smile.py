"""Forwards from put-call parity, and volatility smiles from cleaned quotes.

See docs/MARKET_DATA.md section 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import numpy as np
import pandas as pd
from scipy.stats import theilslopes

from optengine import binomial
from optengine.bounds import discount_factor
from optengine.implied_vol import SolverStatus, solve
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    NumericalLimitError,
    OptionKind,
    finite,
)
from optengine.market_data import CleanChain, Settlement

# Judgement-based limits for the parity forward (docs/MARKET_DATA.md section 6).
NEAR_THE_MONEY = 0.05  # |strike / spot - 1|
MIN_PAIRS = 5
MIN_CONSISTENT_SHARE = 0.8

EUROPEAN_APPROXIMATION = (
    "European approximation: SPY options are American. These volatilities ignore early "
    "exercise and tend to be too high. They are not an American calibration."
)


class ForwardProblem(StrEnum):
    INSUFFICIENT = "insufficient_pairs"
    INCONSISTENT = "inconsistent_pairs"


class ForwardEstimationError(ValueError):
    def __init__(self, problem: ForwardProblem, message: str) -> None:
        super().__init__(message)
        self.problem = problem


@dataclass(frozen=True, slots=True)
class ForwardEstimate:
    forward: float
    pairs: int
    consistent_share: float  # pairs whose bid-ask range contains the estimate
    uncertainty: float  # typical half-width of one pair's bid-ask range
    parity_rate: float  # rate implied by the slope across strikes; a diagnostic only


@dataclass(frozen=True)
class Smile:
    """Implied volatilities for one root and expiry.

    ``points`` has one row per out-of-the-money quote: strike, kind, moneyness (K/F), mid,
    half_spread, status, volatility, volatility_uncertainty, poorly_identified and
    early_exercise_premium (SPY only).
    """

    root: str
    settlement: Settlement
    expiry: date
    years: float
    forward: float
    forward_estimate: ForwardEstimate | None  # None when the forward uses a given yield
    points: pd.DataFrame
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SmileFailure:
    root: str
    expiry: date
    reason: str


@dataclass(frozen=True)
class SmileSet:
    chain: CleanChain
    smiles: tuple[Smile, ...]
    failures: tuple[SmileFailure, ...]


def estimate_forward(
    quotes: pd.DataFrame, spot: float, rate: float, years: float
) -> ForwardEstimate:
    """Median parity forward, F = K + exp(rT) (C - P), over near-the-money strikes.

    ``quotes`` must hold one root and one expiry, so each pair shares its settlement. The
    median resists a few bad quotes. A set that disagrees too widely is refused: this
    happens with unsynchronised quotes, and with a wrong ``rate`` because the pair
    forwards then drift with the strike.
    """
    if quotes[["root", "expiry"]].drop_duplicates().shape[0] > 1:
        raise InvalidInputError("quotes", "must contain a single root and expiry")
    columns = ["strike", "mid", "half_spread"]
    calls = quotes.loc[quotes["kind"] == "call", columns]
    puts = quotes.loc[quotes["kind"] == "put", columns]
    pairs = calls.merge(puts, on="strike", suffixes=("_call", "_put"))
    # The small allowance keeps strikes that sit exactly on the edge.
    pairs = pairs[(pairs["strike"] / spot - 1.0).abs() <= NEAR_THE_MONEY + 1e-9]
    if len(pairs) < MIN_PAIRS:
        raise ForwardEstimationError(
            ForwardProblem.INSUFFICIENT,
            f"{len(pairs)} call-put pairs near the money; at least {MIN_PAIRS} are needed.",
        )

    growth = 1.0 / discount_factor(rate, years)
    difference = pairs["mid_call"] - pairs["mid_put"]
    forwards = pairs["strike"] + growth * difference
    half_widths = growth * (pairs["half_spread_call"] + pairs["half_spread_put"])
    forward = float(np.median(forwards))
    consistent = float(((forwards - forward).abs() <= half_widths).mean())
    if consistent < MIN_CONSISTENT_SHARE:
        raise ForwardEstimationError(
            ForwardProblem.INCONSISTENT,
            f"Only {consistent:.0%} of pairs agree on one forward within their bid-ask spreads. "
            "The quotes may not be simultaneous, or the rate may be wrong.",
        )
    # Parity makes C - P linear in K with slope -exp(-rT). Theil-Sen is a robust slope.
    slope = float(theilslopes(difference, pairs["strike"])[0])
    return ForwardEstimate(
        forward=forward,
        pairs=len(pairs),
        consistent_share=consistent,
        uncertainty=float(np.median(half_widths)),
        parity_rate=-float(np.log(-slope)) / years if slope < 0 else float("nan"),
    )


def build_smiles(chain: CleanChain, rate: float, dividend_yield: float | None = None) -> SmileSet:
    """Implied volatility across strikes for every root and expiry in the chain.

    SPX forwards come from parity, so ``dividend_yield`` must be omitted. SPY options are
    American and parity is not exact, so SPY needs an explicit yield.
    """
    rate = finite("rate", rate)
    snapshot = chain.snapshot
    american = snapshot.instrument.style is ExerciseStyle.AMERICAN
    if american and dividend_yield is None:
        raise InvalidInputError("dividend_yield", "is required for SPY")
    if not american and dividend_yield is not None:
        raise InvalidInputError("dividend_yield", "must be omitted: the SPX forward uses parity")

    smiles, failures = [], []
    for (expiry, root), group in chain.quotes.groupby(["expiry", "root"], sort=True):
        years = float(group["years"].iloc[0])
        estimate = None
        if american:
            forward = snapshot.spot * discount_factor(dividend_yield - rate, years)
        else:
            try:
                estimate = estimate_forward(group, snapshot.spot, rate, years)
            except ForwardEstimationError as error:
                failures.append(SmileFailure(str(root), expiry.date(), str(error)))
                continue
            forward = estimate.forward
        smiles.append(
            Smile(
                root=str(root),
                settlement=group["settlement"].iloc[0],
                expiry=expiry.date(),
                years=years,
                forward=forward,
                forward_estimate=estimate,
                points=_points(group, forward, rate, years, snapshot.spot if american else None),
                warnings=(EUROPEAN_APPROXIMATION,) if american else (),
            )
        )
    return SmileSet(chain, tuple(smiles), tuple(failures))


def _points(
    group: pd.DataFrame, forward: float, rate: float, years: float, american_spot: float | None
) -> pd.DataFrame:
    # With spot = F and yield = r the model reads S exp(-qT) = F exp(-rT), so only the
    # forward and the rate enter. The delayed index level is not used at all.
    market = Market(forward, rate, rate)
    rows = []
    for quote in group.itertuples():
        kind = OptionKind(quote.kind)
        if (kind is OptionKind.CALL) != (quote.strike >= forward):
            continue  # keep out-of-the-money quotes: puts below the forward, calls above
        contract = Contract(kind, quote.strike, years)
        # A locked quote has no spread, but its price is still only known to a tick.
        result = solve(contract, market, quote.mid, max(quote.half_spread, 0.005))
        premium = None
        if american_spot is not None and result.status is SolverStatus.CONVERGED:
            premium = _early_exercise_premium(
                contract, american_spot, forward, rate, result.volatility
            )
        rows.append(
            {
                "strike": quote.strike,
                "kind": kind.value,
                "moneyness": quote.strike / forward,
                "mid": quote.mid,
                "half_spread": quote.half_spread,
                "status": result.status.value,
                "volatility": result.volatility,
                "volatility_uncertainty": result.volatility_uncertainty,
                "poorly_identified": bool(result.warnings),
                "early_exercise_premium": premium,
            }
        )
    return pd.DataFrame(rows)


def _early_exercise_premium(
    contract: Contract, spot: float, forward: float, rate: float, volatility: float
) -> float | None:
    """American minus European tree value: the size of what the approximation ignores."""
    dividend_yield = rate - float(np.log(forward / spot)) / contract.expiry
    market = Market(spot, rate, dividend_yield)
    american = Contract(contract.kind, contract.strike, contract.expiry, ExerciseStyle.AMERICAN)
    try:
        return binomial.price(american, market, volatility, 200) - binomial.price(
            contract, market, volatility, 200
        )
    except NumericalLimitError:
        return None
