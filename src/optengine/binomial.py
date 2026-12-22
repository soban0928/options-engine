"""Cox-Ross-Rubinstein binomial tree for European and American options.

See docs/MATHEMATICS.md section 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from optengine.bounds import MAX_EXPONENT, discount_factor, zero_volatility_price
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    Market,
    NumericalLimitError,
    integer_at_least,
    non_negative,
)

DEFAULT_STEPS = 500


@dataclass(frozen=True, slots=True)
class TreeResult:
    price: float
    steps: int
    warnings: tuple[str, ...]


def price_with_warnings(
    contract: Contract, market: Market, volatility: float, steps: int = DEFAULT_STEPS
) -> TreeResult:
    """The tree price, with a warning if the tree has missed a better exercise time.

    An American tree exercises only at its own time steps. When volatility is very low the
    best time can fall between two steps, and the price then lands below the exact lower
    bound. The price is reported as computed and is not raised to the bound.
    """
    value = price(contract, market, volatility, steps)
    shortfall = zero_volatility_price(contract, market) - value
    warnings = ()
    # A European tree satisfies its own bound exactly, so only American prices can fall short.
    if shortfall > 1e-9 * contract.strike:
        warnings = (
            f"The tree price is {shortfall:.2g} below the exact lower bound because exercise "
            "is only possible at tree steps. Use more steps.",
        )
    return TreeResult(value, steps, warnings)


def minimum_steps(expiry: float, market: Market, volatility: float) -> int:
    """Smallest step count that gives a risk-neutral probability strictly inside (0, 1).

    The condition d < exp((r - q) dt) < u is equivalent to N > (r - q)^2 T / sigma^2.
    """
    ratio = (market.rate - market.dividend_yield) * math.sqrt(expiry) / volatility
    threshold = ratio * ratio
    if not math.isfinite(threshold):
        raise NumericalLimitError("volatility is too small for a binomial tree with this carry")
    return math.floor(threshold) + 1


def price(
    contract: Contract, market: Market, volatility: float, steps: int = DEFAULT_STEPS
) -> float:
    """Option price by backward induction through a recombining tree."""
    volatility = non_negative("volatility", volatility)
    steps = integer_at_least("steps", steps, 1)
    if volatility * math.sqrt(contract.expiry) == 0.0:
        return zero_volatility_price(contract, market)

    dt = contract.expiry / steps
    log_up = volatility * math.sqrt(dt)  # u = exp(log_up), d = 1/u
    _check_overflow(market, log_up * steps)
    discount_factor(market.rate, contract.expiry)  # raises if discounting would overflow
    up_probability = _up_probability(contract.expiry, market, volatility, steps)
    step_discount = discount_factor(market.rate, dt)

    # A node after i steps with j up-moves has spot S * u^(2j - i). Every node therefore
    # lies on one ladder S * u^k, k = -N..N, and step i uses every second rung.
    ladder = market.spot * np.exp(log_up * np.arange(-steps, steps + 1))
    exercise_value = np.maximum(contract.sign * (ladder - contract.strike), 0.0)

    values = exercise_value[::2]  # payoffs at expiry
    for step in range(steps - 1, -1, -1):
        # values[1:] are the up-moves and values[:-1] the down-moves.
        values = step_discount * (
            up_probability * values[1:] + (1.0 - up_probability) * values[:-1]
        )
        if contract.style is ExerciseStyle.AMERICAN:
            exercise_now = exercise_value[steps - step : steps + step + 1 : 2]
            values = np.maximum(values, exercise_now)
    return float(values[0])


def _up_probability(expiry: float, market: Market, volatility: float, steps: int) -> float:
    """p = (exp((r - q) dt) - d) / (u - d), refusing values outside (0, 1).

    A value outside (0, 1) means the tree itself allows arbitrage. Clamping it would
    silently price a different model.
    """
    dt = expiry / steps
    log_up = volatility * math.sqrt(dt)
    if log_up == 0.0:  # underflow: u = d = 1, so the formula below would divide zero by zero
        raise NumericalLimitError("expiry or volatility is too small for a binomial tree")
    needed = minimum_steps(expiry, market, volatility)
    probability = math.nan
    if steps >= needed:
        # expm1(x) = exp(x) - 1 keeps full precision when dt is small.
        growth = math.expm1((market.rate - market.dividend_yield) * dt)
        down = math.expm1(-log_up)
        probability = (growth - down) / (math.expm1(log_up) - down)
    if not 0.0 < probability < 1.0:
        raise NumericalLimitError(
            f"{steps} steps give a risk-neutral probability outside (0, 1); "
            f"use at least {max(needed, steps + 1)} steps"
        )
    return probability


def _check_overflow(market: Market, largest_log_move: float) -> None:
    if math.log(market.spot) + largest_log_move > MAX_EXPONENT:
        raise NumericalLimitError(
            "the highest tree node is too large for double precision; "
            "reduce steps, volatility or expiry"
        )
