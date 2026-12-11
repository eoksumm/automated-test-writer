def shipping_cents(subtotal, remote):
    base = 0 if subtotal >= 5000 else 495
    return base + (300 if remote else 0)


def discount_cents(subtotal, quantity):
    if quantity >= 10:
        return min(subtotal * 15 // 100, 2000)
    if quantity >= 5:
        return subtotal * 5 // 100
    return 0


def refund_cents(paid, days):
    if days > 30:
        return 0
    if days > 14:
        return paid - min(paid, 500)
    return paid
