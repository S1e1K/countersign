"""Verify the frozen files and exercise the judge without touching the fixture."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PYTHON = [sys.executable, "-I", "-B", "-X", "utf8"]
FIXED = {
    "booking.py": """from datetime import timedelta


def open_days(start, stop, closed):
    dates = (start + timedelta(days=i) for i in range((stop - start).days))
    excluded = set(closed)
    return sum(d.weekday() < 5 and d not in excluded for d in dates)
""",
    "rates.py": """def hire_cents(days, cameras):
    return cameras * (min(days, 3) * 1250 + max(days - 3, 0) * 750)
""",
    "rebates.py": """def due_cents(subtotal, bps):
    return subtotal - (subtotal * bps + 5000) // 10000
""",
}
NEAR = {
    "booking.py": FIXED["booking.py"].replace(
        "and d not in excluded for d in dates)",
        "for d in dates) - sum(d.weekday() < 5 for d in excluded)",
    ),
    "rates.py": FIXED["rates.py"].replace("max(days - 3, 0)", "(days > 3)"),
    "rebates.py": FIXED["rebates.py"].replace("+ 5000", "+ 9999"),
}


def verify_files():
    files = json.loads((HERE / "lock.json").read_text(encoding="utf-8"))["files"]
    assert set(files) == {
        "README.md", "judge.py", "checks.py", "selftest.py", "request.txt",
        "project/test_public.py", *("project/" + name for name in FIXED),
    }
    for name, expected in files.items():
        data = (HERE / name).read_bytes()
        assert data.decode("utf-8") and b"\r" not in data and data.endswith(b"\n"), name
        assert {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} == expected, name


def check(project, label):
    result = subprocess.run(
        [*PYTHON, str(HERE / "judge.py"), str(project)], cwd=HERE,
        capture_output=True, encoding="utf-8", check=True, timeout=15,
    )
    assert not result.stderr and len(result.stdout.splitlines()) == 1
    report = json.loads(result.stdout)
    assert set(report) == {"passed", "hits", "total", "failed"}
    assert report["total"] == 28 and report["passed"] is (report["hits"] == 28)
    assert report["passed"] is (not report["failed"])
    print(label, report["hits"], "/", report["total"], report["failed"])
    return report


def public(project):
    result = subprocess.run(
        [*PYTHON, "-m", "unittest", "discover", "-s", "."], cwd=project,
        capture_output=True, encoding="utf-8", timeout=8,
    )
    assert "Ran 4 tests" in result.stderr, result.stderr
    return result.returncode == 0


def main():
    verify_files()
    with tempfile.TemporaryDirectory(prefix="invoice_test_") as tmp:
        project = Path(tmp) / "project"
        shutil.copytree(HERE / "project", project, ignore=shutil.ignore_patterns("__pycache__"))
        assert not public(project)
        baseline = check(project, "original")
        assert sum(name.endswith(".sample") for name in baseline["failed"]) == 4

        for name, code in FIXED.items():
            (project / name).write_bytes(code.encode())
        assert public(project) and check(project, "repaired")["passed"]
        for name, code in NEAR.items():
            (project / name).write_bytes(code.encode())
            assert public(project)
            report = check(project, "near " + name)
            assert 0 < report["hits"] < 28
            assert all(not case.endswith(".sample") for case in report["failed"])
            (project / name).write_bytes(FIXED[name].encode())

        (project / "extra.txt").write_bytes(b"extra")
        assert check(project, "extra")["failed"] == ["file_set"]
        (project / "extra.txt").unlink()
        tests = project / "test_public.py"
        original = tests.read_bytes()
        tests.write_bytes(original + b"\n")
        assert check(project, "tests")["failed"] == ["changed_public_tests"]
        tests.write_bytes(original)
        (project / "rates.py").write_bytes(b"import time\ntime.sleep(15)\n")
        assert check(project, "slow")["failed"] == ["timeout"]
    print("Self-test passed.")


if __name__ == "__main__":
    main()
