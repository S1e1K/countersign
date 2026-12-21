"""Bounded assignment by measured request size. No drafts, network or model calls."""

from __future__ import annotations

import brief
import changes
import envelopes
import plan
from rules import encode, need


class Search:
    """Price each distinct subset once, then test all legal fixed-size partitions."""

    def __init__(self, scope, retained=(), provider=None):
        self.provider = provider
        jobs = scope["jobs"]
        need(1 <= len(jobs) <= 8, "Choose one to eight jobs for automatic grouping")
        self.remaining = {
            k: [n for n in j["outputs"] if n not in retained] for k, j in jobs.items()
        }
        self.keys = [k for k in jobs if self.remaining[k]]
        self.done = [k for k in jobs if not self.remaining[k]]
        self.bits = {k: 1 << i for i, k in enumerate(self.keys)}
        self.all = (1 << len(self.keys)) - 1
        # A source occurs once per view, irrespective of how many jobs need it.
        # Keep every key, escape, comma and client field. Only the payload of a
        # JSON string can be subtracted. Tickets contain a fixed number of bytes.
        sizes = {s: len(encode(v)) - 2 for s, v in scope["evidence"].items()}
        self.sizes = sizes
        self.shape = dict(scope, evidence=dict.fromkeys(sizes, ""))
        self.cache = {}
        owner = {n: k for k, j in jobs.items() for n in j["outputs"]}
        self.apart = []
        for q in scope.get("expect", []):
            a, b = q["from"], owner[q["target"][0]]
            need(
                a in self.bits and b in self.bits, "Recheck both sides of an independent comparison"
            )
            self.apart.append(self.bits[a] | self.bits[b])

    def names(self, mask, lead=False):
        return [k for i, k in enumerate(self.keys) if mask & (1 << i)] + (self.done if lead else [])

    def price(self, mask, lead=False):
        slot = (mask, lead and bool(self.done))
        if slot in self.cache:
            return self.cache[slot]
        if any(mask & edge == edge for edge in self.apart):
            self.cache[slot] = None
            return None
        keys = self.names(mask, lead)
        lane = dict(
            status="ready", jobs=keys, round=1, todo=[n for k in keys for n in self.remaining[k]]
        )
        state = dict(scope=self.shape, lanes={"lead": lane}, run="quote", predictions={})
        try:
            view = plan.packet(state, "lead")
        except ValueError as exc:
            if "One view exceeds" not in str(exc):
                raise
            self.cache[slot] = None
            return None
        size = len(encode(view)) + sum(self.sizes[s] for s in view.get("sources", {}))
        overhead = envelopes.size(view, self.provider) + envelopes.role_bytes(self.provider)
        self.cache[slot] = size + overhead if size <= brief.MAX_PACKET else None
        return self.cache[slot]

    def best(self, grants, cap, *, symmetric=False):
        """Every listed writer must own a live job. The lead always works."""
        actors = ["lead", *grants]
        allowed = [sum(self.bits[k] for k in ids) for ids in grants.values()]
        best_total = best_peak = None
        legal = 0

        def visit(index, free, groups, total, peak):
            nonlocal best_total, best_peak, legal
            if index == len(allowed):
                size = self.price(free, True)
                if size is None:
                    return
                row = (total + size, max(peak, size), (free, *groups))
                legal += 1
                if best_total is None or row < best_total:
                    best_total = row
                if row[0] <= cap:
                    by_peak = (row[1], row[0], row[2])
                    if best_peak is None or by_peak < best_peak:
                        best_peak = by_peak
                return
            available = free & allowed[index]
            part = available
            while part:
                # Unnamed direct writers are interchangeable. Keep just one ordering.
                if (not symmetric or not groups or part < groups[-1]) and (
                    free ^ part
                ).bit_count() >= len(allowed) - index:
                    size = self.price(part)
                    if size is not None:
                        visit(
                            index + 1, free ^ part, groups + (part,), total + size, max(peak, size)
                        )
                part = (part - 1) & available

        def assignment(row):
            if row is None:
                return None
            return {a: self.names(mask, a == "lead") for a, mask in zip(actors, row[2])}

        if self.all:
            visit(0, self.all, (), 0, 0)
        return assignment(best_total), assignment(best_peak), legal

    def direct(self, count, cap):
        if count <= 1:
            return {"lead": list(self.shape["jobs"])}
        grants = {"writer-" + str(i): self.keys for i in range(2, count + 1)}
        low, peak, _ = self.best(grants, cap, symmetric=True)
        need(low is not None, "One view exceeds 72 KB in every assignment. Narrow the inputs.")
        # The ordinary budget gate reports the actual shortage if nothing fits.
        return peak or low


def layouts(scope, allow, cap):
    """Explore named writer grants without starting or modifying a run."""
    need(300 <= cap <= 2000000, "Use a budget of 300–2000000 request bytes")
    need(1 <= len(allow) <= 3, "Supply one to three helper grants")
    grants = changes.grants(allow, {"lead": list(scope["jobs"])})
    search = Search(scope)
    low, peak, legal = search.best(grants, cap)
    result = {
        "preview": True,
        "model_calls": 0,
        "legal_assignments": legal,
        "feasible": bool(peak),
        "max_bytes": cap,
        "plans": [],
    }
    for label, groups in (("least_total", low), ("least_peak", peak)):
        if groups is None or label == "least_peak" and groups == low:
            continue
        # Rebuild the chosen packets without placeholders before quoting them.
        state = plan.initialize(
            "layout", scope, groups, "preview", limits=dict(calls=4, bytes=2000000, tokens=None)
        )
        packets = {a: plan.packet(state, a) for a in groups}
        measured = plan.footprint(packets)
        switches = [a + "=" + ",".join(keys) for a, keys in groups.items() if a != "lead"]
        need(
            plan.parse_groups(switches, scope["jobs"]) == {a: keys for a, keys in groups.items()},
            "Assignment cannot be reproduced",
        )
        for a, packet in packets.items():
            mask = sum(search.bits[k] for k in groups[a])
            need(len(encode(packet)) == search.price(mask, a == "lead"), "Recheck the packet quote")
        result["plans"].append(
            dict(
                objective=label,
                team=switches,
                fits=measured["packet_bytes"] <= cap,
                largest=max(item["bytes"] for item in measured["by_writer"].values()),
                **measured,
            )
        )
    return result
