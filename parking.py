def parking_fee_cents(hours: int, weekend: bool) -> int:
    if hours <= 1:
        return 0
    rate = 150 if weekend else 250
    return min((hours - 1) * rate, 1200)
