"""Order pricing."""

from __future__ import annotations

TAX_RATE = 0.05


def subtotal(items: list[tuple[float, int]]) -> float:
    return round(sum(price * qty for price, qty in items), 2)


def discount(amount: float, percent: float) -> float:
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(amount * (1 - percent / 100), 2)


def total(items: list[tuple[float, int]], percent: float = 0) -> float:
    return round(discount(subtotal(items), percent) * (1 + TAX_RATE), 2)


def describe(items: list[tuple[float, int]]) -> float:
    return f"{len(items)} items, {subtotal(items):.2f} before tax"
