from dataclasses import dataclass, field


@dataclass
class Order:
    customer: str
    items: list[tuple[str, int]] = field(default_factory=list)

    def add(self, sku: str, quantity: int) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.items.append((sku, quantity))


def merge_quantities(items: list[tuple[str, int]]) -> dict[str, int]:
    """Combine repeated SKUs into one quantity each."""
    merged: dict[str, int] = {}
    for sku, qty in items:
        merged[sku] = merged.get(sku, 0) + qty
    return merged
