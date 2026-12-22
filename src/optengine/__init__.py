"""Options pricing and risk analytics engine.

Conventions (docs/MATHEMATICS.md): time in years of 365 days; rates, yields and
volatility as annual decimals (0.05 is 5%); rates and yields continuously compounded.
"""

from optengine.inputs import (
    Contract,
    ExerciseStyle,
    InvalidInputError,
    Market,
    NumericalLimitError,
    OptionKind,
)

__version__ = "0.1.0"

__all__ = [
    "Contract",
    "ExerciseStyle",
    "InvalidInputError",
    "Market",
    "NumericalLimitError",
    "OptionKind",
    "__version__",
]
