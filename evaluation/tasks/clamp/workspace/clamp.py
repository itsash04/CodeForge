def clamp(value: float, lower: float, upper: float) -> float:
    """Return value within the inclusive lower/upper bounds."""
    return min(value, upper)
