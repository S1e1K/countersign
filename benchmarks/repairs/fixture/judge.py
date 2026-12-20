"""For trusted local submissions only. A timed temporary copy is not a sandbox."""

import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from checks import NAMES

TIMEOUT = 3
FILES = {"booking.py", "rates.py", "rebates.py", "test_public.py"}


def ordinary(path, kind):
    info = path.lstat()
    return kind(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def grade(project):
    if not ordinary(project, stat.S_ISDIR):
        return ["invalid_project"]
    entries = {entry.name for entry in project.iterdir()}
    if "__pycache__" in entries and ordinary(project / "__pycache__", stat.S_ISDIR):
        entries.remove("__pycache__")
    if entries != FILES or not all(ordinary(project / name, stat.S_ISREG) for name in FILES):
        return ["file_set"]

    contents = {name: (project / name).read_bytes() for name in FILES}
    lock = json.loads((HERE / "lock.json").read_text(encoding="utf-8"))
    expected = lock["files"]["project/test_public.py"]["sha256"]
    if hashlib.sha256(contents["test_public.py"]).hexdigest() != expected:
        return ["changed_public_tests"]

    with tempfile.TemporaryDirectory(prefix="invoice_") as tmp:
        work = Path(tmp)
        for name, data in contents.items():
            (work / name).write_bytes(data)
        (work / "checks.py").write_bytes((HERE / "checks.py").read_bytes())
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "checks.py"],
            cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=TIMEOUT, check=True,
        )
        hits = json.loads((work / "hits.json").read_text(encoding="utf-8"))
        if not isinstance(hits, list) or not all(name in NAMES for name in hits):
            return ["invalid_report"]
        return [name for name in NAMES if name not in hits]


def main():
    try:
        failed = grade(Path(sys.argv[1])) if len(sys.argv) == 2 else ["arguments"]
    except subprocess.TimeoutExpired:
        failed = ["timeout"]
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        failed = ["grading_error"]
    hits = sum(name not in failed for name in NAMES) if set(failed) <= set(NAMES) else 0
    print(json.dumps(dict(passed=not failed, hits=hits, total=len(NAMES), failed=failed)))


if __name__ == "__main__":
    main()
