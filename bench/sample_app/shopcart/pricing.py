"""Prices are integers in paise, so money never goes through floating point."""


def apply_discount(price: int, percent: int) -> int:
    """Price after a percentage discount. ``percent`` must be between 0 and 100."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return price - price * percent // 100


def line_total(unit_price: int, quantity: int) -> int:
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    return unit_price * quantity


def order_total(lines: list[tuple[int, int]]) -> int:
    """Sum of (unit_price, quantity) lines."""
    return sum(line_total(price, qty) for price, qty in lines)


def paginate(items: list, page: int, size: int) -> list:
    """Return one page of ``items``. Pages start at 1."""
    start = (page - 1) * size
    return items[start : start + size]
