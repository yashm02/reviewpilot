def parse_quantity(text: str) -> int:
    """Parse a quantity typed by a customer, e.g. " 3 "."""
    value = int(text.strip())
    if value <= 0:
        raise ValueError("quantity must be positive")
    return value
