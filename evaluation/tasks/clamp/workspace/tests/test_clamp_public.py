from clamp import clamp


def test_value_inside_range_is_unchanged() -> None:
    assert clamp(5, 0, 10) == 5


def test_value_above_range_is_capped() -> None:
    assert clamp(12, 0, 10) == 10
