"""Monte Carlo prices for European options under risk-neutral geometric Brownian motion.

See docs/MATHEMATICS.md section 7.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.special import ndtr, ndtri

from optengine.bounds import MAX_EXPONENT, discount_factor, zero_volatility_price
from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    NumericalLimitError,
    finite,
    integer_at_least,
    non_negative,
)

DEFAULT_PATHS = 100_000
# Below this many informative samples the normal approximation behind the interval is poor.
MIN_INFORMATIVE_SAMPLES = 100
# The variance squares and sums payoffs, so they must stay below about 1e154.
MAX_PAYOFF = 1e140


@dataclass(frozen=True, slots=True)
class MonteCarloResult:
    price: float
    # Both are None when the sample contains no usable information about its own error.
    standard_error: float | None
    confidence_interval: tuple[float, float] | None
    confidence: float
    paths: int  # payoff evaluations, so an antithetic pair counts as two
    antithetic: bool
    seed: int
    positive_payoffs: int
    warnings: tuple[str, ...]


def price(
    contract: Contract,
    market: Market,
    volatility: float,
    *,
    seed: int,
    paths: int = DEFAULT_PATHS,
    antithetic: bool = False,
    confidence: float = 0.95,
) -> MonteCarloResult:
    """Estimate a European price by sampling the terminal spot.

    A European payoff depends only on the terminal spot, whose distribution is known, so
    one exact step to expiry is enough and there is no time-discretisation error.

    ``paths`` counts payoff evaluations. Antithetic sampling uses ``paths / 2`` random
    draws, so both estimators do the same number of evaluations.
    """
    volatility = non_negative("volatility", volatility)
    confidence = _validate(contract, seed, paths, antithetic, confidence)
    total_volatility = volatility * math.sqrt(contract.expiry)

    if total_volatility == 0.0:
        exact = zero_volatility_price(contract, market)
        return MonteCarloResult(
            price=exact,
            standard_error=0.0,
            confidence_interval=(exact, exact),
            confidence=confidence,
            paths=0,
            antithetic=antithetic,
            seed=seed,
            positive_payoffs=0,
            warnings=("The outcome is certain, so the exact value is returned without sampling.",),
        )

    rng = np.random.default_rng(seed)
    if antithetic:
        draws = rng.standard_normal(paths // 2)
        first = _discounted_payoffs(contract, market, total_volatility, draws)
        second = _discounted_payoffs(contract, market, total_volatility, -draws)
        # The two payoffs in a pair are dependent. Only the pair averages are
        # independent of each other, so the standard error must be based on them.
        samples = 0.5 * (first + second)
        positive = int(np.count_nonzero(first) + np.count_nonzero(second))
    else:
        draws = rng.standard_normal(paths)
        samples = _discounted_payoffs(contract, market, total_volatility, draws)
        positive = int(np.count_nonzero(samples))

    estimate = float(np.mean(samples))
    standard_error: float | None = float(np.std(samples, ddof=1)) / math.sqrt(samples.size)
    interval = None
    if standard_error == 0.0:
        # Identical samples mean that nothing was learned, not that the error is zero.
        standard_error = None
    else:
        half_width = float(ndtri(0.5 + 0.5 * confidence)) * standard_error
        interval = (estimate - half_width, estimate + half_width)

    return MonteCarloResult(
        price=estimate,
        standard_error=standard_error,
        confidence_interval=interval,
        confidence=confidence,
        paths=paths,
        antithetic=antithetic,
        seed=seed,
        positive_payoffs=positive,
        warnings=_warnings(contract, total_volatility, paths, positive),
    )


def _discounted_payoffs(
    contract: Contract, market: Market, total_volatility: float, draws: np.ndarray
) -> np.ndarray:
    """exp(-rT) * payoff(S_T), with S_T = S exp((r - q)T - w^2/2 + w Z)."""
    drift = (market.rate - market.dividend_yield) * contract.expiry - 0.5 * total_volatility**2
    log_growth = drift + total_volatility * draws
    if math.log(market.spot) + float(np.max(log_growth)) > MAX_EXPONENT:
        raise NumericalLimitError("a simulated spot is too large for double precision")
    terminal_spot = market.spot * np.exp(log_growth)
    payoff = np.maximum(contract.sign * (terminal_spot - contract.strike), 0.0)
    discounted = discount_factor(market.rate, contract.expiry) * payoff
    if float(np.max(discounted)) > MAX_PAYOFF:
        raise NumericalLimitError("payoffs are too large to compute their variance")
    return discounted


def _warnings(
    contract: Contract, total_volatility: float, paths: int, positive: int
) -> tuple[str, ...]:
    warnings = []
    if positive == 0:
        warnings.append(
            f"None of the {paths} payoffs is positive. The estimate of zero says only that "
            "exercise is rare, and no confidence interval is available."
        )
    elif positive < MIN_INFORMATIVE_SAMPLES:
        warnings.append(
            f"Only {positive} of {paths} payoffs are positive. "
            "The standard error and confidence interval are unreliable."
        )
    # A call payoff is unbounded. Its variance comes mainly from draws near Z = 2w, so the
    # sample must reach that far for the standard error to be trustworthy.
    if contract.sign > 0 and paths * ndtr(-2.0 * total_volatility) < MIN_INFORMATIVE_SAMPLES:
        warnings.append(
            "Volatility over the option's life is so high that rare, very large payoffs "
            "dominate. The standard error is probably too small."
        )
    return tuple(warnings)


def _validate(
    contract: Contract, seed: int, paths: int, antithetic: bool, confidence: float
) -> float:
    if contract.style is not ExerciseStyle.EUROPEAN:
        raise InvalidInputError("style", "this Monte Carlo method prices European options only")
    integer_at_least("seed", seed, 0)
    integer_at_least("paths", paths, 4 if antithetic else 2)
    if antithetic and paths % 2:
        raise InvalidInputError("paths", "must be even for antithetic sampling")
    confidence = finite("confidence", confidence)
    if not 0.0 < confidence < 1.0:
        raise InvalidInputError("confidence", "must be strictly between 0 and 1")
    return confidence
