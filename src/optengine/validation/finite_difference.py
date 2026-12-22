"""American prices from the pricing equation: an algorithm unrelated to the tree.

The Black-Scholes equation is solved backwards in time on a grid in x = ln(S) with an
implicit scheme. After each step the value is raised to the exercise value wherever
exercising is better. Used only as a reference for validation.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.linalg import solve_banded

from optengine.inputs import Contract, Market


def american_price(
    contract: Contract, market: Market, volatility: float, nodes: int = 1201, steps: int = 3000
) -> float:
    r, q, tau = market.rate, market.dividend_yield, contract.expiry
    half_width = 7 * volatility * math.sqrt(tau) + abs(r - q) * tau
    x = math.log(market.spot) + np.linspace(-half_width, half_width, nodes)  # spot in the middle
    dx, dt = x[1] - x[0], tau / steps
    spot = np.exp(x)
    exercise = np.maximum(contract.sign * (spot - contract.strike), 0.0)

    diffusion = 0.5 * volatility**2 / dx**2
    convection = (r - q - 0.5 * volatility**2) / (2 * dx)
    bands = np.zeros((3, nodes))
    bands[0, 2:] = -dt * (diffusion + convection)
    bands[1, 1:-1] = 1 + dt * (2 * diffusion + r)
    bands[2, :-2] = -dt * (diffusion - convection)
    bands[1, [0, -1]] = 1.0  # edges: prescribed values

    values = exercise.copy()
    for step in range(1, steps + 1):
        elapsed = step * dt
        for edge in (0, -1):
            held = contract.sign * (
                spot[edge] * math.exp(-q * elapsed) - contract.strike * math.exp(-r * elapsed)
            )
            values[edge] = max(exercise[edge], held)
        values = np.maximum(solve_banded((1, 1), bands, values), exercise)
    return float(values[nodes // 2])
