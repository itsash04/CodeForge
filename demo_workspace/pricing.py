"""Tiny intentionally flawed project for trying CodeForge end-to-end."""


def calculate_discount(price: float, percent: float) -> float:
    """Return the final price after a percentage discount."""
    # Deliberate bug: subtracts percentage points as a currency amount.
    return price - percent
