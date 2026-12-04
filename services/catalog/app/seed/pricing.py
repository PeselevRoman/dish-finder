"""Deterministic ILS prices (whole shekels) per price band."""

from decimal import Decimal

from dish_common.vocabulary import Price

_RANGES = {Price.budget: (25, 45), Price.mid: (46, 75), Price.premium: (76, 120)}


def price_ils(price: Price, dish_id: int) -> Decimal:
    lo, hi = _RANGES[price]
    mixed = (dish_id * 2654435761 + 12345) % (2**32)
    return Decimal(lo + mixed % (hi - lo + 1))
