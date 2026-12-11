from dataclasses import dataclass
from typing import Callable

import shop


@dataclass(frozen=True)
class Scenario:
    function: Callable
    argument_types: tuple
    rules: str
    variants: dict


SCENARIOS = {
    item.function.__name__: item
    for item in (
        Scenario(
            shop.shipping_cents,
            (int, bool),
            "Standard shipping costs 495 cents below 5000 cents, and zero from "
            "5000 cents inclusive. Remote delivery always adds 300 cents.",
            {
                "Free shipping starts one cent late":
                    lambda subtotal, remote: (0 if subtotal > 5000 else 495)
                    + (300 if remote else 0),
                "Remote fee disappears with free base shipping":
                    lambda subtotal, remote: shop.shipping_cents(
                        subtotal, remote and subtotal < 5000
                    ),
                "Wrong standard shipping fee":
                    lambda subtotal, remote: shop.shipping_cents(subtotal, remote)
                    + (5 if subtotal < 5000 else 0),
            },
        ),
        Scenario(
            shop.discount_cents,
            (int, int),
            "Fewer than five items get no discount. Five to nine get 5%. Ten "
            "or more get 15%, capped at 2000 cents. Round down to whole cents.",
            {
                "Five-item discount starts at six":
                    lambda subtotal, quantity: shop.discount_cents(
                        subtotal, 4 if quantity == 5 else quantity
                    ),
                "Ten-item discount starts at eleven":
                    lambda subtotal, quantity: shop.discount_cents(
                        subtotal, 9 if quantity == 10 else quantity
                    ),
                "Upper discount cap is missing":
                    lambda subtotal, quantity: subtotal * 15 // 100
                    if quantity >= 10 else shop.discount_cents(subtotal, quantity),
            },
        ),
        Scenario(
            shop.refund_cents,
            (int, int),
            "Up to 14 days inclusive, refund the full amount. From day 15 "
            "through day 30 inclusive, deduct 500 cents without going below "
            "zero. After day 30, the refund is zero.",
            {
                "Refund window closes one day early":
                    lambda paid, days: 0 if days == 30 else shop.refund_cents(paid, days),
                "Fee applies a day too soon":
                    lambda paid, days: shop.refund_cents(paid, 15 if days == 14 else days),
                "Small late refund may turn negative":
                    lambda paid, days: paid - 500
                    if 15 <= days <= 30 else shop.refund_cents(paid, days),
            },
        ),
    )
}
