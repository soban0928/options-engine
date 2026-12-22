"""Synthetic option chains with a known volatility smile.

These quotes are invented. They exist so that tests and demonstrations are reproducible,
need no network and can be compared with a known answer. They describe no real market.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pandas as pd

from optengine import binomial, black_scholes
from optengine.inputs import Contract, ExerciseStyle, Market, OptionKind
from optengine.market_data import ChainSnapshot, Instrument, years_to_expiry

AS_OF = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
RATE = 0.04
DIVIDEND_YIELD = 0.015
SPOT = {Instrument.SPX: 5000.0, Instrument.SPY: 500.0}
TICK = {Instrument.SPX: 0.05, Instrument.SPY: 0.01}
# The first two expiries carry both an AM-settled and a PM-settled SPX series.
EXPIRIES = {
    "SPX": (date(2027, 1, 15), date(2027, 3, 19), date(2027, 9, 17)),
    "SPXW": (date(2027, 1, 15), date(2027, 3, 19)),
    "SPY": (date(2027, 1, 15), date(2027, 3, 19), date(2027, 9, 17)),
}
STRIKE_RATIOS = tuple(round(0.70 + 0.01 * i, 2) for i in range(61))  # 0.70 to 1.30


def true_volatility(strike: float, forward: float, years: float) -> float:
    """The smile used to create the prices: a downward skew with curvature."""
    x = math.log(strike / forward) / math.sqrt(max(years, 1 / 12))
    return 0.18 - 0.10 * x + 0.10 * x * x


def true_forward(instrument: Instrument, years: float) -> float:
    return SPOT[instrument] * math.exp((RATE - DIVIDEND_YIELD) * years)


def model_price(instrument: Instrument, kind: OptionKind, strike: float, years: float) -> float:
    """Exact synthetic value: European for SPX, American (500-step tree) for SPY."""
    volatility = true_volatility(strike, true_forward(instrument, years), years)
    contract = Contract(kind, strike, years, instrument.style)
    market = Market(SPOT[instrument], RATE, DIVIDEND_YIELD)
    if instrument.style is ExerciseStyle.EUROPEAN:
        return black_scholes.price(contract, market, volatility)
    return binomial.price(contract, market, volatility)


def chain(instrument: Instrument) -> ChainSnapshot:
    """A full chain in yfinance's column layout, with bids and asks on a price grid."""
    tick = TICK[instrument]
    rows = []
    for root, settlement in instrument.roots.items():
        for expiry in EXPIRIES[root]:
            years = years_to_expiry(expiry, settlement, AS_OF)
            for ratio in STRIKE_RATIOS:
                strike = round(ratio * SPOT[instrument], 2)
                for kind in OptionKind:
                    value = model_price(instrument, kind, strike, years)
                    half_spread = tick + 0.005 * value
                    bid = math.floor(max(value - half_spread, 0) / tick) * tick
                    ask = math.ceil((value + half_spread) / tick) * tick
                    rows.append(
                        {
                            "contractSymbol": _symbol(root, expiry, kind, strike),
                            "strike": strike,
                            "bid": round(bid, 2),
                            "ask": round(ask, 2),
                            "quoteTime": AS_OF.isoformat(),
                            "contractSize": "REGULAR",
                            "currency": "USD",
                        }
                    )
    return ChainSnapshot(
        instrument=instrument,
        quotes=pd.DataFrame(rows),
        spot=SPOT[instrument],
        as_of=AS_OF,
        source="Synthetic example, not market data",
        is_synthetic=True,
        spot_time=AS_OF,
    )


def _symbol(root: str, expiry: date, kind: OptionKind, strike: float) -> str:
    letter = "C" if kind is OptionKind.CALL else "P"
    return f"{root}{expiry:%y%m%d}{letter}{round(strike * 1000):08d}"
