"""Discounting, zero-volatility values and no-arbitrage price bounds.

See docs/MATHEMATICS.md section 5.
"""

from __future__ import annotations

import math

from optengine.inputs import Contract, ExerciseStyle, Market, NumericalLimitError, OptionKind

# exp(x) overflows double precision a little above x = 709.
MAX_EXPONENT = 700.0


def discount_factor(rate: float, time: float) -> float:
    """Value today of one unit paid after ``time`` years: exp(-rate * time)."""
    exponent = -rate * time
    if abs(exponent) > MAX_EXPONENT:
        raise NumericalLimitError(
            f"rate x time = {rate * time:.4g} is too large for double precision"
        )
    return math.exp(exponent)


def deterministic_payoff(contract: Contract, market: Market, time: float) -> float:
    """Present value of exercising at ``time`` if the spot grows at exactly r - q.

    The discounted payoff max(sign * (F_t - K), 0) * exp(-r t) simplifies to
    max(sign * (S exp(-q t) - K exp(-r t)), 0).
    """
    spot_value = market.spot * discount_factor(market.dividend_yield, time)
    strike_value = contract.strike * discount_factor(market.rate, time)
    return max(contract.sign * (spot_value - strike_value), 0.0)


def zero_volatility_price(contract: Contract, market: Market) -> float:
    """Exact price when volatility is zero, so the spot path is known in advance.

    A European holder exercises at expiry. An American holder picks the best time:
    now, expiry, or the one interior turning point where
    d/dt [S exp(-q t) - K exp(-r t)] = 0, which gives t* = ln(r K / (q S)) / (r - q).
    """
    at_expiry = deterministic_payoff(contract, market, contract.expiry)
    if contract.style is ExerciseStyle.EUROPEAN:
        return at_expiry

    best = max(deterministic_payoff(contract, market, 0.0), at_expiry)
    r, q = market.rate, market.dividend_yield
    # The logarithm needs r and q to be non-zero with the same sign. If r = q the
    # derivative never changes sign, so there is no turning point.
    if r * q > 0 and r != q:
        turning_point = (math.log(r / q) + math.log(contract.strike / market.spot)) / (r - q)
        if 0.0 < turning_point < contract.expiry:
            best = max(best, deterministic_payoff(contract, market, turning_point))
    return best


def price_bounds(contract: Contract, market: Market) -> tuple[float, float]:
    """No-arbitrage (lower, upper) bounds that hold for every volatility.

    The lower bound is the zero-volatility price. The holder may always commit to
    exercising at a fixed time, and by Jensen's inequality that strategy is worth at
    least its deterministic value.
    """
    lower = zero_volatility_price(contract, market)
    if contract.kind is OptionKind.CALL:
        asset, carry = market.spot, market.dividend_yield
    else:
        asset, carry = contract.strike, market.rate
    upper = asset * discount_factor(carry, contract.expiry)
    if contract.style is ExerciseStyle.AMERICAN:
        # With a positive yield or rate, immediate exercise allows a larger value.
        upper = max(asset, upper)
    return lower, upper
