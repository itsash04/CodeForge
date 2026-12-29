from safe_divide import safe_divide


def test_normal_division() -> None:
    assert safe_divide(9, 3) == 3.0


def test_fractional_result() -> None:
    assert safe_divide(5, 2) == 2.5
