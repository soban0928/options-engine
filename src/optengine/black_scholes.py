"""Black-Scholes-Merton prices and Greeks for European options.

See docs/MATHEMATICS.md sections 3 and 4.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from scipy.special import ndtr  # standard normal distribution function N(x)

from optengine.bounds import discount_factor, price_bounds, zero_volatility_price
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    NumericalLimitError,
    OptionKind,
    non_negative,
)

DAYS_PER_YEAR = 365.0
ONE_PERCENTAGE_POINT = 0.01


class UndefinedGreeksError(ValueError):
    """Greeks are infinite or undefined at expiry and at zero volatility."""


@dataclass(frozen=True, slots=True)
class ReportingGreeks:
    """Greeks in the units shown to users."""

    delta: float  # price change per 1 currency unit of spot
    gamma: float  # Delta change per 1 currency unit of spot
    vega_per_point: float  # price change per volatility point (0.01)
    theta_per_day: float  # price change per calendar day
    rho_per_point: float  # price change per percentage point of rate (0.01)


@dataclass(frozen=True, slots=True)
class Greeks:
    """Greeks as raw derivatives in engine units (years and decimals)."""

    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float

    def to_reporting_units(self) -> ReportingGreeks:
        return ReportingGreeks(
            delta=self.delta,
            gamma=self.gamma,
            vega_per_point=self.vega * ONE_PERCENTAGE_POINT,
            theta_per_day=self.theta / DAYS_PER_YEAR,
            rho_per_point=self.rho * ONE_PERCENTAGE_POINT,
        )


def price(contract: Contract, market: Market, volatility: float) -> float:
    """European option price, including the expiry and zero-volatility limits."""
    volatility = _validate(contract, volatility)
    total_volatility = volatility * math.sqrt(contract.expiry)
    if total_volatility == 0.0:
        return zero_volatility_price(contract, market)

    sign = contract.sign
    d1, d2 = _d1_d2(contract, market, total_volatility)
    spot_value = market.spot * discount_factor(market.dividend_yield, contract.expiry)
    strike_value = contract.strike * discount_factor(market.rate, contract.expiry)
    # N(-x) is evaluated directly for puts: 1 - N(x) loses all accuracy in the tail.
    value = sign * (spot_value * ndtr(sign * d1) - strike_value * ndtr(sign * d2))

    # Subtracting two nearly equal terms can land a rounding error outside the
    # bounds, for example at -1e-17. This only removes that rounding error.
    lower, upper = price_bounds(contract, market)
    return float(min(max(value, lower), upper))


def greeks(contract: Contract, market: Market, volatility: float) -> Greeks:
    """Analytical Delta, Gamma, Vega, Theta and Rho as raw derivatives.

    Theta is the change as calendar time passes, so it is minus the derivative with
    respect to time to expiry. Rho holds the dividend yield fixed.
    """
    volatility = _validate(contract, volatility)
    root_time = math.sqrt(contract.expiry)
    total_volatility = volatility * root_time
    if total_volatility == 0.0:
        raise UndefinedGreeksError(
            "Greeks need time to expiry and volatility above zero; "
            "some are infinite or undefined at the limit"
        )

    sign = contract.sign
    r, q = market.rate, market.dividend_yield
    d1, d2 = _d1_d2(contract, market, total_volatility)
    yield_factor = discount_factor(q, contract.expiry)
    spot_value = market.spot * yield_factor
    strike_value = contract.strike * discount_factor(r, contract.expiry)
    density = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    exercise_spot = spot_value * float(ndtr(sign * d1))
    exercise_strike = strike_value * float(ndtr(sign * d2))

    result = Greeks(
        delta=sign * yield_factor * float(ndtr(sign * d1)),
        gamma=yield_factor * density / market.spot / total_volatility,
        vega=spot_value * density * root_time,
        theta=(
            -spot_value * density * volatility / (2.0 * root_time)
            - sign * r * exercise_strike
            + sign * q * exercise_spot
        ),
        rho=sign * contract.expiry * exercise_strike,
    )
    values = (result.delta, result.gamma, result.vega, result.theta, result.rho)
    if not all(math.isfinite(value) for value in values):
        raise NumericalLimitError("a Greek is too large for double precision at these inputs")
    return result


def _validate(contract: Contract, volatility: float) -> float:
    if contract.style is not ExerciseStyle.EUROPEAN:
        raise InvalidInputError("style", "Black-Scholes-Merton prices European options only")
    return non_negative("volatility", volatility)


def _d1_d2(contract: Contract, market: Market, total_volatility: float) -> tuple[float, float]:
    """d1 and d2, written around their midpoint.

    ln(F/K)/w + w/2 and ln(F/K)/w - w/2 equal the textbook forms but avoid computing
    d2 as a difference of two large numbers.
    """
    ratio = market.spot / contract.strike
    if ratio == 0.0 or math.isinf(ratio):
        raise NumericalLimitError("spot / strike is outside double precision")
    log_forward_moneyness = (
        math.log(ratio) + (market.rate - market.dividend_yield) * contract.expiry
    )
    centre = log_forward_moneyness / total_volatility
    return centre + 0.5 * total_volatility, centre - 0.5 * total_volatility


def parity_gap(contract: Contract, market: Market, volatility: float) -> float:
    """C - P - (S exp(-qT) - K exp(-rT)), which is zero apart from rounding.

    ``contract`` supplies the strike and expiry; its kind does not matter.
    """
    call, put = (
        price(replace(contract, kind=kind), market, volatility)
        for kind in (OptionKind.CALL, OptionKind.PUT)
    )
    forward_value = market.spot * discount_factor(
        market.dividend_yield, contract.expiry
    ) - contract.strike * discount_factor(market.rate, contract.expiry)
    return call - put - forward_value
