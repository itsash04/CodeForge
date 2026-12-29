from retry_after import parse_retry_after


def test_parses_positive_seconds() -> None:
    assert parse_retry_after("15") == 15


def test_parses_zero() -> None:
    assert parse_retry_after("0") == 0
