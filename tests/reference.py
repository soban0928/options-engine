"""Benchmark contracts and pricing references that do not use the engine's formulas."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.integrate import quad

from optengine import Contract, ExerciseStyle, Market, OptionKind

CALL, PUT = OptionKind.CALL, OptionKind.PUT
EUROPEAN, AMERICAN = ExerciseStyle.EUROPEAN, ExerciseStyle.AMERICAN


@dataclass(frozen=True)
class Case:
    """One set of inputs with its European prices (docs/VALIDATION.md section 2)."""

    name: str
    spot: float
    strike: float
    expiry: float
    rate: float
    dividend_yield: float
    volatility: float
    call: float
    put: float

    @property
    def market(self) -> Market:
        return Market(self.spot, self.rate, self.dividend_yield)

    def contract(self, kind: OptionKind, style: ExerciseStyle = EUROPEAN) -> Contract:
        return Contract(kind, self.strike, self.expiry, style)

    def value(self, kind: OptionKind) -> float:
        return self.call if kind is CALL else self.put


# Computed once in 50-digit decimal arithmetic and confirmed by numerical integration.
CASES = (
    Case("B1", 100, 100, 1.0, 0.05, 0.0, 0.20, 10.450583572186, 5.573526022257),
    Case("B2", 42, 40, 0.5, 0.10, 0.0, 0.20, 4.759422392872, 0.808599372900),
    Case("B3", 100, 105, 0.75, 0.04, 0.02, 0.25, 7.049872663280, 10.435459725567),
    Case("B4", 100, 80, 2.0, 0.03, 0.06, 0.35, 23.550338198680, 10.199457213704),
    Case("B5", 100, 130, 0.25, 0.01, 0.0, 0.15, 0.000573724286, 29.675979635956),
    Case("B6", 100, 100, 1.0, -0.01, 0.0, 0.20, 7.513058243602, 8.518074952019),
)
BY_NAME = {case.name: case for case in CASES}


def integrated_price(contract: Contract, market: Market, volatility: float) -> float:
    """European price by integrating the discounted payoff over the normal density.

    This evaluates the risk-neutral expectation directly and never uses d1, d2 or N(x).
    """
    time = contract.expiry
    drift = (market.rate - market.dividend_yield - 0.5 * volatility**2) * time
    scale = volatility * math.sqrt(time)
    kink = (math.log(contract.strike / market.spot) - drift) / scale

    def integrand(z: float) -> float:
        payoff = contract.sign * (market.spot * math.exp(drift + scale * z) - contract.strike)
        return payoff * math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)

    # Integrate where the option pays off, split at the peak of the density.
    low, high = (
        (kink, max(kink, 0.0) + 40) if contract.kind is CALL else (min(kink, 0.0) - 40, kink)
    )
    middle = min(max(0.0, low), high)
    total = sum(
        quad(integrand, a, b, epsabs=1e-13, epsrel=1e-13, limit=200)[0]
        for a, b in ((low, middle), (middle, high))
        if a < b
    )
    return math.exp(-market.rate * time) * total


def random_inputs(count: int, seed: int) -> list[tuple[Market, float, float, float]]:
    """Synthetic (market, strike, expiry, volatility) sets, with negative r and q included."""
    rng = np.random.default_rng(seed)
    return [
        (
            Market(100.0, rng.uniform(-0.05, 0.12), rng.uniform(-0.05, 0.12)),
            rng.uniform(50, 180),
            rng.uniform(0.02, 4.0),
            rng.uniform(0.05, 0.9),
        )
        for _ in range(count)
    ]
