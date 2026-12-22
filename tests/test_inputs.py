import dataclasses
import math

import numpy as np
import pytest

from optengine import Contract, InvalidInputError, Market
from optengine.inputs import integer_at_least
from tests.reference import CALL, PUT

BAD_NUMBERS = [math.nan, math.inf, -math.inf, "100", None, True, 1 + 2j]


@pytest.mark.parametrize("value", [*BAD_NUMBERS, 0.0, -1.0])
def test_strike_and_spot_must_be_positive_finite_numbers(value):
    with pytest.raises(InvalidInputError, match="strike") as caught:
        Contract(CALL, value, 1.0)
    assert caught.value.field == "strike"
    with pytest.raises(InvalidInputError, match="spot"):
        Market(value, 0.05)


@pytest.mark.parametrize("value", [*BAD_NUMBERS, -1e-9])
def test_expiry_must_be_finite_and_not_negative(value):
    with pytest.raises(InvalidInputError, match="expiry"):
        Contract(CALL, 100, value)


@pytest.mark.parametrize("value", BAD_NUMBERS)
def test_rates_must_be_finite(value):
    with pytest.raises(InvalidInputError, match="rate"):
        Market(100, value)
    with pytest.raises(InvalidInputError, match="dividend_yield"):
        Market(100, 0.05, value)


def test_plain_strings_are_not_accepted_as_enums():
    with pytest.raises(InvalidInputError, match="kind"):
        Contract("call", 100, 1.0)
    with pytest.raises(InvalidInputError, match="style"):
        Contract(CALL, 100, 1.0, "european")


def test_negative_rates_and_expiry_today_are_valid():
    assert Market(100, -0.01, -0.02).rate == -0.01
    assert Contract(PUT, 100, 0).expiry == 0.0


def test_inputs_are_immutable():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Contract(CALL, 100, 1.0).strike = 90
    with pytest.raises(dataclasses.FrozenInstanceError):
        Market(100, 0.05).spot = 90


def test_numpy_scalars_become_python_floats():
    """A float32 input must not reduce the precision of later arithmetic."""
    assert type(Market(np.float32(100), 0.05).spot) is float
    assert type(Contract(CALL, np.int64(100), 1.0).strike) is float


def test_sign_convention():
    assert Contract(CALL, 100, 1.0).sign == 1
    assert Contract(PUT, 100, 1.0).sign == -1


@pytest.mark.parametrize("value", [1.0, "5", True, None, 0])
def test_integer_validation(value):
    with pytest.raises(InvalidInputError, match="steps"):
        integer_at_least("steps", value, 1)
    assert integer_at_least("steps", np.int64(5), 1) == 5
