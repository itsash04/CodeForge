from safe_divide import safe_divide


def test_positive_numerator_and_zero_denominator() -> None:
    assert safe_divide(10, 0) is None


def test_zero_over_zero_returns_none() -> None:
    assert safe_divide(0, 0) is None


def test_negative_division() -> None:
    assert safe_divide(-8, 2) == -4.0
