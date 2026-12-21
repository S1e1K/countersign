"""Print the trusted solo entry points for a host to include in its initial prompt."""
from pathlib import Path
import argparse
import sys


def combine(countersign, catchword):
    parts = []
    for name, root in (("countersign", countersign), ("catchword", catchword)):
        entry = Path(root) / "SKILL.md"
        if entry.is_symlink() or not entry.is_file() or entry.stat().st_size > 8192:
            raise ValueError("Expected a short local SKILL.md")
        data = entry.read_text("utf-8")
        if not data.startswith("---\nname: " + name + "\n") or "\x00" in data:
            raise ValueError("Unexpected skill entry")
        parts.append(f"Apply local {Path(root).as_posix()}/SKILL.md:\n{data}")
    return "\n".join(parts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catchword", type=Path, required=True)
    a = p.parse_args()
    try:
        text = combine(Path(__file__).resolve().parent.parent, a.catchword)
    except (ValueError, OSError) as e:
        p.error(str(e))
    sys.stdout.buffer.write(text.encode("utf8"))
