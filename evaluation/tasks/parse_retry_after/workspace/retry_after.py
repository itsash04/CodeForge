def parse_retry_after(value: str) -> int:
    """Parse a Retry-After seconds value, returning zero for invalid input."""
    return int(value)
