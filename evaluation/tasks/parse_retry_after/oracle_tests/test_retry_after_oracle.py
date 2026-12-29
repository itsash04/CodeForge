from retry_after import parse_retry_after


def test_tolerates_surrounding_whitespace() -> None:
    assert parse_retry_after("  3  ") == 3


def test_invalid_and_empty_values_return_zero() -> None:
    assert parse_retry_after("invalid") == 0
    assert parse_retry_after("") == 0


def test_negative_values_return_zero() -> None:
    assert parse_retry_after("-5") == 0
