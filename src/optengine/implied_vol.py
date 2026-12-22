"""Implied volatility of European options with a bracketed root solver.

See docs/MATHEMATICS.md section 8.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from scipy.optimize import brentq

from optengine import black_scholes
from optengine.bounds import price_bounds
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    OptionKind,
    non_negative,
    positive,
)

# The supported numerical domain. It is not a mathematical bound on volatility.
MIN_VOLATILITY = 1e-4
MAX_VOLATILITY = 5.0
# Time value below this fraction of the option's scale is rounding noise.
RELATIVE_PRICE_TOLERANCE = 1e-12
# Warn when the price uncertainty moves the answer by more than one volatility point.
MAX_VOLATILITY_UNCERTAINTY = 0.01
HALF_A_CENT = 0.005


class SolverStatus(StrEnum):
    CONVERGED = "converged"
    EXPIRED = "expired"
    BELOW_LOWER_BOUND = "below_lower_bound"
    AT_LOWER_BOUND = "at_lower_bound"
    AT_OR_ABOVE_UPPER_BOUND = "at_or_above_upper_bound"
    OUTSIDE_SEARCH_RANGE = "outside_search_range"


@dataclass(frozen=True, slots=True)
class ImpliedVolResult:
    status: SolverStatus
    message: str
    lower_bound: float
    upper_bound: float
    # The fields below are None unless the solver converged.
    volatility: float | None = None
    vega: float | None = None
    repricing_error: float | None = None
    # Largest change in volatility when the price moves by ``price_uncertainty`` either way.
    volatility_uncertainty: float | None = None
    warnings: tuple[str, ...] = ()


def solve(
    contract: Contract,
    market: Market,
    observed_price: float,
    price_uncertainty: float = HALF_A_CENT,
) -> ImpliedVolResult:
    """Find the volatility at which the European model price equals ``observed_price``.

    ``price_uncertainty`` is how far the true price could be from the observed one, such
    as half a cent for rounding or half the bid-ask spread. It drives the warning only.
    """
    if contract.style is not ExerciseStyle.EUROPEAN:
        raise InvalidInputError("style", "implied volatility is defined for European options only")
    observed_price = non_negative("observed_price", observed_price)
    price_uncertainty = positive("price_uncertainty", price_uncertainty)
    lower, upper = price_bounds(contract, market)

    def failed(status: SolverStatus, message: str) -> ImpliedVolResult:
        return ImpliedVolResult(status, message, lower, upper)

    if contract.expiry == 0.0:
        return failed(SolverStatus.EXPIRED, "An expired option carries no volatility information.")

    # By put-call parity an in-the-money price minus its lower bound is the price of the
    # out-of-the-money option with the same strike and expiry. Solving for that one keeps
    # the solver from subtracting two large, nearly equal numbers at every step.
    time_value = observed_price - lower
    tolerance = RELATIVE_PRICE_TOLERANCE * max(market.spot, contract.strike, upper)
    if time_value < -tolerance:
        return failed(
            SolverStatus.BELOW_LOWER_BOUND,
            "The price is below the no-arbitrage lower bound. It may be stale or rounded.",
        )
    if time_value <= tolerance:
        return failed(
            SolverStatus.AT_LOWER_BOUND,
            "The price has no measurable time value, so any small volatility fits it.",
        )
    if observed_price >= upper - tolerance:
        return failed(
            SolverStatus.AT_OR_ABOVE_UPPER_BOUND,
            "The price reaches the no-arbitrage upper bound, so no finite volatility fits it.",
        )

    target = contract if lower == 0.0 else _opposite(contract)

    lowest, highest = (
        black_scholes.price(target, market, limit) for limit in (MIN_VOLATILITY, MAX_VOLATILITY)
    )
    if not lowest <= time_value <= highest:
        side = "below" if time_value < lowest else "above"
        return failed(
            SolverStatus.OUTSIDE_SEARCH_RANGE,
            f"The solution lies {side} the supported range of "
            f"{MIN_VOLATILITY:.2%} to {MAX_VOLATILITY:.0%}.",
        )

    def root(value: float) -> float:
        def price_gap(volatility: float) -> float:
            return black_scholes.price(target, market, volatility) - value

        return float(brentq(price_gap, MIN_VOLATILITY, MAX_VOLATILITY, xtol=1e-13, rtol=1e-13))

    volatility = root(time_value)
    vega = black_scholes.greeks(target, market, volatility).vega

    # Solve again at both ends of the price range. Dividing by vega would be cheaper, but
    # vega changes quickly at low volatility and can hide an error of several points.
    low, high = time_value - price_uncertainty, time_value + price_uncertainty
    lowest_fit = root(low) if low > lowest else 0.0
    highest_fit = root(high) if high < highest else float("inf")
    uncertainty = max(volatility - lowest_fit, highest_fit - volatility)
    warnings = ()
    if uncertainty > MAX_VOLATILITY_UNCERTAINTY:
        warnings = (
            f"Poorly identified: a price change of {price_uncertainty:.4g} can move the implied "
            "volatility by more than one point.",
        )
    return ImpliedVolResult(
        status=SolverStatus.CONVERGED,
        message="Solved.",
        lower_bound=lower,
        upper_bound=upper,
        volatility=volatility,
        vega=vega,
        repricing_error=black_scholes.price(contract, market, volatility) - observed_price,
        volatility_uncertainty=uncertainty,
        warnings=warnings,
    )


def _opposite(contract: Contract) -> Contract:
    other = OptionKind.PUT if contract.kind is OptionKind.CALL else OptionKind.CALL
    return replace(contract, kind=other)
