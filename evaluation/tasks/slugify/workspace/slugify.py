def slugify(value: str) -> str:
    """Convert a title to a lowercase hyphen-separated slug."""
    return value.lower().replace(" ", "-")
