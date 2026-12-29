import pytest
from clamp import clamp


def test_value_below_range_is_raised_to_lower_bound() -> None:
    assert clamp(-2, 0, 10) == 0


def test_equal_bounds_are_valid() -> None:
    assert clamp(12, 4, 4) == 4


def test_reversed_bounds_raise() -> None:
    with pytest.raises(ValueError):
        clamp(5, 10, 0)
