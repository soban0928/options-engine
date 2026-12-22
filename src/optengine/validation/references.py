"""Benchmark contracts with stored prices that do not come from the engine.

See docs/VALIDATION.md section 2.
"""

from __future__ import annotations

from dataclasses import dataclass

from optengine.inputs import Contract, ExerciseStyle, Market, OptionKind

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

# Label, contract, market and volatility, including negative rates and yields.
AMERICAN_CASES = (
    ("B1 put", Contract(PUT, 100, 1.0, AMERICAN), Market(100, 0.05), 0.20),
    ("B3 put", Contract(PUT, 105, 0.75, AMERICAN), Market(100, 0.04, 0.02), 0.25),
    ("B4 call", Contract(CALL, 80, 2.0, AMERICAN), Market(100, 0.03, 0.06), 0.35),
    ("B6 call, r = -1%", Contract(CALL, 100, 1.0, AMERICAN), Market(100, -0.01), 0.20),
    ("Put, r = -2%, q = -5%", Contract(PUT, 110, 2.0, AMERICAN), Market(100, -0.02, -0.05), 0.25),
    ("Short put, r = 10%", Contract(PUT, 50, 5 / 12, AMERICAN), Market(50, 0.10), 0.40),
)
