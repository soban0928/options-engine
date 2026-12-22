"""Validated, immutable inputs shared by every pricing method.

Volatility is not part of ``Market``: it is the unknown in the implied-volatility
problem, so pricing functions take it as a separate argument.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from numbers import Integral, Real


class InvalidInputError(ValueError):
    """An input breaks a documented rule. ``field`` names the input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


class NumericalLimitError(ValueError):
    """Inputs are valid, but the method cannot represent the calculation reliably."""


class OptionKind(StrEnum):
    CALL = "call"
    PUT = "put"


class ExerciseStyle(StrEnum):
    EUROPEAN = "european"
    AMERICAN = "american"


@dataclass(frozen=True, slots=True)
class Contract:
    """An option on one unit of the underlying. ``expiry`` is in years."""

    kind: OptionKind
    strike: float
    expiry: float
    style: ExerciseStyle = ExerciseStyle.EUROPEAN

    def __post_init__(self) -> None:
        if not isinstance(self.kind, OptionKind):
            raise InvalidInputError("kind", "must be an OptionKind")
        if not isinstance(self.style, ExerciseStyle):
            raise InvalidInputError("style", "must be an ExerciseStyle")
        # object.__setattr__ is how a frozen dataclass stores a normalised value.
        object.__setattr__(self, "strike", positive("strike", self.strike))
        object.__setattr__(self, "expiry", non_negative("expiry", self.expiry))

    @property
    def sign(self) -> int:
        """+1 for a call and -1 for a put, so the payoff is max(sign * (S - K), 0)."""
        return 1 if self.kind is OptionKind.CALL else -1


@dataclass(frozen=True, slots=True)
class Market:
    """Market state. Rates are continuously compounded annual decimals."""

    spot: float
    rate: float
    dividend_yield: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "spot", positive("spot", self.spot))
        object.__setattr__(self, "rate", finite("rate", self.rate))
        object.__setattr__(self, "dividend_yield", finite("dividend_yield", self.dividend_yield))


def finite(field: str, value: float) -> float:
    """Return ``value`` as a Python float, or raise if it is not a finite real number."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise InvalidInputError(field, "must be a real number")
    if not math.isfinite(value):
        raise InvalidInputError(field, "must be finite")
    return float(value)


def positive(field: str, value: float) -> float:
    number = finite(field, value)
    if number <= 0:
        raise InvalidInputError(field, "must be greater than zero")
    return number


def non_negative(field: str, value: float) -> float:
    number = finite(field, value)
    if number < 0:
        raise InvalidInputError(field, "must not be negative")
    return number


def integer_at_least(field: str, value: int, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise InvalidInputError(field, "must be an integer")
    if value < minimum:
        raise InvalidInputError(field, f"must be at least {minimum}")
    return int(value)
