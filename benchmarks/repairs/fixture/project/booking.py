from datetime import date, timedelta


def open_days(start: date, stop: date, closed: list[date]) -> int:
    days = 0
    while start < stop:
        if start.weekday() < 5:
            days += 1
        start += timedelta(days=1)
    return max(0, days - len(closed))
