"""Hypothetical risk scenarios: full revaluation and Greek-based attribution.

See docs/MATHEMATICS.md section 9. Scenarios carry no probabilities, so nothing here is a
Value at Risk.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from numbers import Integral

import numpy as np

from optengine import binomial, black_scholes
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    finite,
    non_negative,
)


@dataclass(frozen=True, slots=True)
class Shock:
    """Changes to the inputs. The dividend yield is unchanged."""

    spot_change: float = 0.0  # relative: -0.10 is a 10% fall
    volatility_change: float = 0.0  # absolute: 0.05 is five volatility points
    rate_change: float = 0.0  # absolute: 0.01 is one percentage point
    years_elapsed: float = 0.0

    def __post_init__(self) -> None:
        for field in ("spot_change", "volatility_change", "rate_change"):
            object.__setattr__(self, field, finite(field, getattr(self, field)))
        object.__setattr__(self, "years_elapsed", non_negative("years_elapsed", self.years_elapsed))
        if self.spot_change <= -1.0:
            raise InvalidInputError("spot_change", "must leave the spot above zero")


@dataclass(frozen=True, slots=True)
class Attribution:
    """Second-order Greek estimate of a profit or loss, term by term."""

    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float
    residual: float  # full revaluation minus the sum of the terms

    @property
    def estimate(self) -> float:
        return self.delta + self.gamma + self.vega + self.theta + self.rho


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    base_value: float
    shocked_value: float
    profit_and_loss: float
    attribution: Attribution | None  # None when the Greeks are not available
    warnings: tuple[str, ...]


def evaluate(
    contract: Contract,
    market: Market,
    volatility: float,
    quantity: int,
    shock: Shock,
    steps: int = binomial.DEFAULT_STEPS,
) -> ScenarioResult:
    """Revalue a position after a shock and explain the change with Greeks.

    A negative quantity is a short position. European options use the closed formula and
    American options the tree, with the same number of steps before and after the shock.
    """
    if isinstance(quantity, bool) or not isinstance(quantity, Integral) or quantity == 0:
        raise InvalidInputError("quantity", "must be a non-zero integer")
    base, base_warnings = _value(contract, market, volatility, steps)
    shocked, shocked_warnings = _value(*_apply(contract, market, volatility, shock), steps)
    change = shocked - base

    warnings = list(dict.fromkeys(base_warnings + shocked_warnings))
    attribution = None
    if contract.style is ExerciseStyle.AMERICAN:
        warnings.append("Greek attribution is available for European options only.")
    else:
        try:
            greeks = black_scholes.greeks(contract, market, volatility)
        except black_scholes.UndefinedGreeksError as error:
            warnings.append(f"No Greek attribution: {error}.")
        else:
            attribution = _attribute(greeks, market, shock, change, quantity)
    return ScenarioResult(
        base_value=quantity * base,
        shocked_value=quantity * shocked,
        profit_and_loss=quantity * change,
        attribution=attribution,
        warnings=tuple(warnings),
    )


def profit_and_loss_grid(
    contract: Contract,
    market: Market,
    volatility: float,
    quantity: int,
    spot_changes: Sequence[float],
    volatility_changes: Sequence[float],
    steps: int = binomial.DEFAULT_STEPS,
) -> np.ndarray:
    """Full-revaluation profit and loss: one row per volatility change, one column per spot."""
    base, _ = _value(contract, market, volatility, steps)
    grid = np.empty((len(volatility_changes), len(spot_changes)))
    for row, volatility_change in enumerate(volatility_changes):
        for column, spot_change in enumerate(spot_changes):
            shocked = _apply(contract, market, volatility, Shock(spot_change, volatility_change))
            grid[row, column] = quantity * (_value(*shocked, steps)[0] - base)
    return grid


def _apply(
    contract: Contract, market: Market, volatility: float, shock: Shock
) -> tuple[Contract, Market, float]:
    if shock.years_elapsed > contract.expiry:
        raise InvalidInputError("years_elapsed", "must not pass the option's expiry")
    if volatility + shock.volatility_change < 0:
        raise InvalidInputError("volatility_change", "must not make volatility negative")
    return (
        replace(contract, expiry=contract.expiry - shock.years_elapsed),
        replace(
            market,
            spot=market.spot * (1.0 + shock.spot_change),
            rate=market.rate + shock.rate_change,
        ),
        volatility + shock.volatility_change,
    )


def _value(
    contract: Contract, market: Market, volatility: float, steps: int
) -> tuple[float, tuple[str, ...]]:
    if contract.style is ExerciseStyle.EUROPEAN:
        return black_scholes.price(contract, market, volatility), ()
    result = binomial.price_with_warnings(contract, market, volatility, steps)
    return result.price, result.warnings


def _attribute(
    greeks: black_scholes.Greeks, market: Market, shock: Shock, change: float, quantity: int
) -> Attribution:
    spot_move = market.spot * shock.spot_change
    terms = {
        "delta": greeks.delta * spot_move,
        "gamma": 0.5 * greeks.gamma * spot_move**2,
        "vega": greeks.vega * shock.volatility_change,
        "theta": greeks.theta * shock.years_elapsed,
        "rho": greeks.rho * shock.rate_change,
    }
    residual = change - sum(terms.values())
    return Attribution(
        **{name: quantity * value for name, value in terms.items()}, residual=quantity * residual
    )
