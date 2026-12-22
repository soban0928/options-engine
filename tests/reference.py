"""Benchmark contracts and pricing references that do not use the engine's formulas."""

from __future__ import annotations

import math

import numpy as np
from scipy.integrate import quad

from optengine import Contract, Market
from optengine.validation.references import (
    AMERICAN,
    AMERICAN_CASES,
    BY_NAME,
    CALL,
    CASES,
    EUROPEAN,
    PUT,
)

__all__ = [
    "AMERICAN",
    "AMERICAN_CASES",
    "BY_NAME",
    "CALL",
    "CASES",
    "EUROPEAN",
    "PUT",
    "integrated_price",
    "random_inputs",
]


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
