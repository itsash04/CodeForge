import pytest

from pricing import calculate_discount


def test_applies_percentage_discount() -> None:
    assert calculate_discount(100.0, 20.0) == pytest.approx(80.0)


def test_zero_discount_keeps_original_price() -> None:
    assert calculate_discount(79.5, 0.0) == pytest.approx(79.5)


def test_full_discount_returns_zero() -> None:
    assert calculate_discount(42.0, 100.0) == pytest.approx(0.0)


def test_rejects_invalid_discount() -> None:
    with pytest.raises(ValueError):
        calculate_discount(100.0, 125.0)
