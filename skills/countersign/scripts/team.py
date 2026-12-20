"""One accountable lead, disjoint writers and a conservative parallelism gate."""

from rules import FILE, RESERVED, digest, need, read, safe_id


def minutes(x, allow_zero=False):
    need(
        type(x) is int and int(not allow_zero) <= x <= 100000,
        "Use whole minutes within the supported range",
    )
    return x


def plan(data):
    need(
        isinstance(data, dict)
        and set(data) - {"lead_work"} == {"lead", "solo", "overhead", "jobs"},
        "Expected lead, solo, overhead and jobs",
    )
    lead = safe_id(data["lead"])
    solo = minutes(data["solo"])
    overhead = minutes(data["overhead"], True)
    jobs = data["jobs"]
    need(isinstance(jobs, dict) and 1 <= len(jobs) <= 32, "Provide 1–32 jobs")
    people = {lead}
    outputs = {}
    lead_minutes = 0

    def own_files(key, files):
        need(isinstance(files, list) and 1 <= len(files) <= 8, "Specify the output files")
        for name in files:
            need(
                isinstance(name, str)
                and FILE.fullmatch(name)
                and not RESERVED.fullmatch(name.split(".")[0]),
                "Invalid output name",
            )
            need(name.casefold() not in outputs, "Multiple writers for the same file")
            outputs[name.casefold()] = key

    if "lead_work" in data:
        work = data["lead_work"]
        need(
            isinstance(work, dict) and set(work) == {"minutes", "files"},
            "Expected lead work minutes and files",
        )
        lead_minutes = minutes(work["minutes"])
        own_files(lead, work["files"])
    for key, row in jobs.items():
        safe_id(key)
        need(
            isinstance(row, dict) and set(row) == {"owner", "reports_to", "minutes", "files"},
            "Invalid job fields",
        )
        owner = safe_id(row["owner"])
        need(owner not in people, "Each concurrent lane needs its own owner")
        people.add(owner)
        safe_id(row["reports_to"])
        minutes(row["minutes"])
        own_files(key, row["files"])

    children = {p: [] for p in people}
    for key, row in jobs.items():
        manager = row["reports_to"]
        need(manager in people, "Unknown reviewer")
        children[manager].append(key)
    depth = {}

    def visit(owner, level):
        need(level <= 2, "Keep at most one intermediate reviewer")
        branches = children[owner]
        if owner != lead and branches:
            need(len(branches) > 1, "A one-person relay adds a handoff. Flatten the plan.")
        costs = []
        for job in branches:
            row = jobs[job]
            depth[job] = level + 1
            costs.append(row["minutes"] + visit(row["owner"], level + 1))
        return max(costs, default=0)

    wall = overhead + max(lead_minutes, visit(lead, 0))
    need(len(depth) == len(jobs), "Cyclic or disconnected reporting lines")
    work = overhead + lead_minutes + sum(item["minutes"] for item in jobs.values())
    reasons = []
    if not lead_minutes and (len(jobs) < 2 or max(depth.values()) == len(jobs)):
        reasons.append("no independent lanes")
    if wall >= solo:
        reasons.append("no projected time saving")
    if work > solo:
        reasons.append("more aggregate work than solo")
    return {
        "decision": "solo" if reasons else "team",
        "reasons": reasons,
        "lead": lead,
        "lead_outputs": data.get("lead_work", {}).get("files", []),
        "estimated_minutes": {"solo": solo, "parallel": wall, "aggregate": work},
        "first_wave": sorted(k for k, r in jobs.items() if not children[r["owner"]]),
        "plan_id": digest(data),
    }


def active(project):
    file = project / "team.json"
    if not file.exists():
        return None
    obj = read(file)
    result = plan(obj["plan"])
    need(result["plan_id"] == obj["id"] and result["decision"] == "team", "Plan changed")
    return obj["plan"]


def children_of(data, owner):
    return sorted(k for k, r in data["jobs"].items() if r["reports_to"] == owner)


def check_scope(data, key, spec):
    need(key in data["jobs"], "Job is not in the active plan")
    need(
        set(data["jobs"][key]["files"]) == set(spec["outputs"]),
        "Outputs must match the job owner's scope",
    )
