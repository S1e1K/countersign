"""Fixed invoice examples. Run only on a trusted temporary project copy."""

import importlib
import json
from datetime import date
from pathlib import Path
import sys


def span(start, stop, *closed):
    parse = date.fromisoformat
    return parse(start), parse(stop), [parse(day) for day in closed]


def sample():
    return span("2025-03-03", "2025-03-10", "2025-03-04", "2025-03-04", "2025-03-08")


CASES = {
    "calendar": [
        ("sample", sample(), 4),
        ("outside", span("2025-03-03", "2025-03-05", "2025-02-28", "2025-03-05"), 2),
        ("repeat", span("2025-03-03", "2025-03-07", "2025-03-06", "2025-03-03",
                        "2025-03-06", "2025-03-05"), 1),
        ("empty", span("2025-03-05", "2025-03-05"), 0),
        ("leap", span("2024-02-28", "2024-03-05", "2024-03-04", "2024-02-29",
                      "2024-03-02"), 2),
        ("weekend", span("2025-03-07", "2025-03-11", "2025-03-08", "2025-03-09"), 2),
        ("closed", span("2025-03-04", "2025-03-06", "2025-03-05", "2025-03-04"), 0),
    ],
    "hire": [
        ("sample", (4, 2), 9000),
        ("empty", (0, 3), 0),
        ("second", (2, 3), 7500),
        ("threshold", (3, 4), 15000),
        ("late", (6, 1), 6000),
        ("many", (13, 3), 33750),
        ("single", (1, 1), 1250),
    ],
    "rebate": [
        ("sample", (9000, 25), 8977),
        ("odd_half", (3, 5000), 1),
        ("below", (1, 4999), 1),
        ("above", (1, 5001), 0),
        ("none", (1234567, 0), 1234567),
        ("full", (54321, 10000), 0),
        ("ordinary", (17383, 175), 17079),
    ],
    "invoice": [
        ("sample", (*sample(), 2, 25), 8977),
        ("free", (*span("2025-03-08", "2025-03-10"), 8, 655), 0),
        ("one", (*span("2025-03-04", "2025-03-05"), 1, 1000), 1125),
        ("tier", (*span("2025-03-03", "2025-03-06"), 2, 1000), 6750),
        ("long", (*span("2025-03-01", "2025-03-15", "2025-03-13", "2025-03-06"),
                  3, 1530), 19057),
        ("new_year", (*span("2024-12-30", "2025-01-07", "2025-01-01", "2025-01-04"),
                      3, 75), 15632),
        ("half", (*span("2025-03-03", "2025-03-10"), 1, 100), 5197),
    ],
}
NAMES = [f"{group}.{name}" for group, rows in CASES.items() for name, _, _ in rows]


def load(module, name):
    try:
        return getattr(importlib.import_module(module), name)
    except (Exception, SystemExit):
        return None


def run():
    sys.path.insert(0, str(Path(__file__).parent))
    days = load("booking", "open_days")
    hire = load("rates", "hire_cents")
    due = load("rebates", "due_cents")

    def invoice(start, stop, closed, cameras, bps):
        return due(hire(days(start, stop, closed), cameras), bps)

    functions = {
        "calendar": (days, ("start", "stop", "closed")),
        "hire": (hire, ("days", "cameras")),
        "rebate": (due, ("subtotal", "bps")),
        "invoice": (invoice, ("start", "stop", "closed", "cameras", "bps")),
    }
    hits = []
    for group, rows in CASES.items():
        function, keys = functions[group]
        for name, args, expected in rows:
            try:
                if name == "sample":
                    actual = function(*args)
                else:
                    actual = function(**dict(zip(keys, args, strict=True)))
                if type(actual) is int and actual == expected:
                    hits.append(f"{group}.{name}")
            except (Exception, SystemExit):
                continue
    Path("hits.json").write_text(json.dumps(hits), encoding="utf-8")


if __name__ == "__main__":
    run()
