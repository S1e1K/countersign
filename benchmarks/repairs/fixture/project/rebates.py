def due_cents(subtotal: int, bps: int) -> int:
    return round(subtotal * (10000 - bps) / 10000)
