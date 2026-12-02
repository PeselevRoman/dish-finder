from dish_common.vocabulary import Price

from app.seed.pricing import price_ils

RANGES = {Price.budget: (25, 45), Price.mid: (46, 75), Price.premium: (76, 120)}


def test_price_stays_inside_range_and_is_deterministic():
    seen = set()
    for price, (lo, hi) in RANGES.items():
        for dish_id in range(500):
            v = price_ils(price, dish_id)
            assert lo <= v <= hi and v == v.to_integral_value()
            assert v == price_ils(price, dish_id)
            seen.add((price, v))
        assert len({v for p, v in seen if p is price}) > 5
