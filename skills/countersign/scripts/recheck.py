"""Propose a bounded follow-up on ordered, independently checkable results."""

from collections import Counter

from rules import need, safe_id


def index(value, size):
    need(type(value) is int and 1 <= value <= size, "Row number outside the table")
    return value


def pick(data, mode="forward"):
    """Select cells only. A proposal never certifies the unchecked remainder."""
    keys = {"rows", "columns", "checked", "changed_row", "budget", "history"}
    need(type(data) is dict and set(data) == keys, "Check the recheck fields")
    n = index(data["rows"], 20000)
    origin = index(data["changed_row"], n)
    cols = data["columns"]
    need(type(cols) is list and 1 <= len(cols) <= 128 and n * len(cols) <= 50000,
         "Expected 1–128 columns and at most 50,000 cells")
    for name in cols:
        safe_id(name)
    need(len(set(cols)) == len(cols), "Repeated column")
    checked = data["checked"]
    need(type(checked) is list and all(safe_id(c) in cols for c in checked)
         and len(set(checked)) == len(checked), "Unknown or duplicate checked column")
    active = [col for col in cols if col not in checked]
    budget = data["budget"]
    need(type(budget) is int and 0 <= budget <= 50000, "Invalid per-cell budget")
    logs = data["history"]
    need(type(logs) is list and len(logs) <= 4096, "Expected comparable history")
    need(mode in ("forward", "relative"), "Unknown method")
    counts = Counter()
    hits = 0
    for item in logs:
        need(type(item) is dict and set(item) == {"changed_row", "affected"},
             "Check historical rows")
        row = index(item["changed_row"], n)
        cells = item["affected"]
        need(type(cells) is list, "Expected affected cells")
        seen = set()
        for cell in cells:
            need(type(cell) is list and len(cell) == 2 and safe_id(cell[0]) in cols,
                 "Unknown affected cell")
            c, r = cell[0], index(cell[1], n)
            need((c, r) not in seen, "Repeated historical cell")
            seen.add((c, r))
            if c in active:
                counts[c, r - row] += 1
                hits += 1
    if mode == "relative":
        need(hits > 0, "No observed effects on open columns. Try --method forward")
    limit = min(n * len(active), budget)
    if mode == "relative":
        order = {k:i for i,k in enumerate(cols)}
        def rank(cell):
            c, r = cell
            return -counts[c, r-origin], abs(r-origin), order[c], r
        candidates = [(c, r) for c in active for r in range(1, n+1)]
        cells = sorted(candidates, key=rank)[:limit]
    elif limit:
        span = (limit + len(active) - 1) // len(active)
        start = min(origin, n - span + 1)
        # Fill the rows from the change first. Slide the window back at the end.
        rows = list(range(origin, start + span)) + list(range(origin-1, start-1, -1))
        cells = [(c, r) for r in rows for c in active][:limit]
    else:
        cells = []
    return {
        "method": mode,
        "proposed": cells,
        "rows_touched": len({r for c,r in cells}),
        "unverified_outside_plan": n * len(active) - len(cells),
        "history_cases": len(logs),
        "historical_support": sum(counts[c, r-origin] > 0 for c,r in cells),
        "verified_now": 0,
    }
