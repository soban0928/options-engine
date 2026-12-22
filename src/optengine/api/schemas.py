"""Requests accepted by the API: ranges, workload limits and unit conversion.

Percentages and days enter here and nowhere else. Every field name states its unit, and
the ``contract``, ``market`` and ``volatility`` properties convert to engine units.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optengine.binomial import DEFAULT_STEPS
from optengine.inputs import Contract, ExerciseStyle, Market, OptionKind
from optengine.monte_carlo import DEFAULT_PATHS
from optengine.scenarios import Shock

DAYS_PER_YEAR = 365.0
DEFAULT_SEED = 20261222
MAX_EXPIRY_DAYS = 30 * 365
MAX_STEPS = 5_000
MAX_CONVERGENCE_STEPS = 1_000
MAX_GRID_STEPS = 500
MAX_PATHS = 1_000_000
MAX_CURVE_POINTS = 201
MAX_CSV_CHARACTERS = 4_000_000
MAX_CSV_ROWS = 20_000

Price = Annotated[float, Field(ge=0.01, le=1_000_000)]
Days = Annotated[float, Field(ge=0, le=MAX_EXPIRY_DAYS)]
RatePct = Annotated[float, Field(ge=-20, le=100)]
VolatilityPct = Annotated[float, Field(ge=0, le=500)]
Kind = Literal["call", "put"]
Style = Literal["european", "american"]
Method = Literal["black_scholes", "binomial", "monte_carlo"]


class Request(BaseModel):
    # Strict: a string is not a number, and an unknown field is an error, not ignored.
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class MarketRequest(Request):
    """A strike, an expiry and a market. Everything the pricing requests share."""

    spot: Price
    strike: Price
    expiry_days: Days
    rate_pct: RatePct
    dividend_yield_pct: RatePct = 0.0

    @property
    def market(self) -> Market:
        return Market(self.spot, self.rate_pct / 100, self.dividend_yield_pct / 100)

    def option(self, kind: str, style: str = "european") -> Contract:
        return Contract(
            OptionKind(kind), self.strike, self.expiry_days / DAYS_PER_YEAR, ExerciseStyle(style)
        )


class VolatilityRequest(MarketRequest):
    volatility_pct: VolatilityPct

    @property
    def volatility(self) -> float:
        return self.volatility_pct / 100


class PriceRequest(VolatilityRequest):
    kind: Kind
    style: Style = "european"
    # None means every method that applies to the exercise style.
    methods: list[Method] | None = Field(default=None, min_length=1, max_length=3)
    steps: int = Field(default=DEFAULT_STEPS, ge=1, le=MAX_STEPS)
    paths: int = Field(default=DEFAULT_PATHS, ge=1_000, le=MAX_PATHS, multiple_of=2)
    seed: int = Field(default=DEFAULT_SEED, ge=0, le=2**53 - 1)
    confidence_pct: Literal[90, 95, 99] = 95

    @model_validator(mode="after")
    def _methods_apply(self) -> Self:
        if self.style == "american":
            unsupported = set(self.methods or []) & {"black_scholes", "monte_carlo"}
            if unsupported:
                raise ValueError(
                    f"methods: {' and '.join(sorted(unsupported))} cannot price an American "
                    "option here; use binomial"
                )
        return self

    @property
    def selected(self) -> set[str]:
        if self.methods is not None:
            return set(self.methods)
        if self.style == "american":
            return {"binomial"}
        return {"black_scholes", "binomial", "monte_carlo"}


class GreeksRequest(VolatilityRequest):
    """European only, so there is no ``style`` field."""


class CurveRequest(VolatilityRequest):
    """European prices and Greeks while one input varies."""

    variable: Literal["spot", "volatility_pct", "expiry_days"]
    # Defaults cover a useful range around the contract.
    low: float | None = None
    high: float | None = None
    points: int = Field(default=121, ge=2, le=MAX_CURVE_POINTS)

    @model_validator(mode="after")
    def _range(self) -> Self:
        limits = {
            "spot": (0.01, 1_000_000),
            "volatility_pct": (0, 500),
            "expiry_days": (0, MAX_EXPIRY_DAYS),
        }[self.variable]
        low, high = self.interval
        if not limits[0] <= low < high <= limits[1]:
            raise ValueError(
                f"low: the range must be increasing and within {limits[0]:g} to {limits[1]:g}"
            )
        return self

    @property
    def interval(self) -> tuple[float, float]:
        if self.variable == "spot":
            low, high = 0.5 * min(self.spot, self.strike), 1.5 * max(self.spot, self.strike)
            low, high = max(low, 0.01), min(high, 1_000_000.0)
        elif self.variable == "volatility_pct":
            low, high = 0.0, min(max(2.5 * self.volatility_pct, 50.0), 500.0)
        else:
            low, high = 0.0, min(max(1.5 * self.expiry_days, 30.0), float(MAX_EXPIRY_DAYS))
        return (low if self.low is None else self.low, high if self.high is None else self.high)


class TreeConvergenceRequest(VolatilityRequest):
    kind: Kind
    max_steps: int = Field(default=MAX_CONVERGENCE_STEPS, ge=50, le=MAX_CONVERGENCE_STEPS)


class MonteCarloConvergenceRequest(VolatilityRequest):
    kind: Kind
    max_paths: int = Field(default=256_000, ge=8_000, le=MAX_PATHS)
    seed: int = Field(default=DEFAULT_SEED, ge=0, le=2**53 - 1)


class ImpliedVolatilityRequest(MarketRequest):
    """European only, so there is no ``style`` field."""

    kind: Kind
    observed_price: float = Field(ge=0, le=1_000_000)
    price_uncertainty: float = Field(default=0.005, gt=0, le=1_000)


class ScenarioRequest(VolatilityRequest):
    kind: Kind
    style: Style = "european"
    quantity: int = Field(default=1, ge=-1_000_000, le=1_000_000)
    spot_change_pct: float = Field(default=0.0, ge=-99, le=500)
    volatility_change_points: float = Field(default=0.0, ge=-500, le=500)
    rate_change_points: float = Field(default=0.0, ge=-50, le=50)
    days_elapsed: Days = 0.0
    grid_spot_changes_pct: list[Annotated[float, Field(ge=-99, le=500)]] = Field(
        default=[-20.0, -15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0, 20.0],
        min_length=1,
        max_length=21,
    )
    grid_volatility_changes_points: list[Annotated[float, Field(ge=-500, le=500)]] = Field(
        default=[-10.0, -5.0, 0.0, 5.0, 10.0, 15.0, 20.0], min_length=1, max_length=15
    )
    steps: int = Field(default=DEFAULT_STEPS, ge=1, le=MAX_GRID_STEPS)

    def shock(self, spot_pct: float | None = None, volatility_points: float | None = None) -> Shock:
        """The requested shock, or a grid cell that keeps its rate and time changes."""
        spot = self.spot_change_pct if spot_pct is None else spot_pct
        points = self.volatility_change_points if volatility_points is None else volatility_points
        return Shock(
            spot_change=spot / 100,
            volatility_change=points / 100,
            rate_change=self.rate_change_points / 100,
            years_elapsed=self.days_elapsed / DAYS_PER_YEAR,
        )


class CsvSmileRequest(Request):
    """The file's text, not its name or location. Nothing is written to disk."""

    instrument: Literal["SPX", "SPY"]
    csv_text: str = Field(min_length=1, max_length=MAX_CSV_CHARACTERS)
    spot: Price
    as_of: str = Field(max_length=40)
    rate_pct: RatePct
    dividend_yield_pct: RatePct | None = None

    @model_validator(mode="after")
    def _as_of(self) -> Self:
        try:
            moment = datetime.fromisoformat(self.as_of)
        except ValueError:
            raise ValueError(
                "as_of: must be an ISO date and time, such as 2027-01-04T15:00:00-05:00"
            ) from None
        if moment.tzinfo is None:
            raise ValueError("as_of: must include a time zone offset, such as -05:00")
        return self

    @property
    def moment(self) -> datetime:
        return datetime.fromisoformat(self.as_of)
