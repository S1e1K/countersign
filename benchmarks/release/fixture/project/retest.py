"""Retest pages after asset edits.

pages(links, changed) -> sorted unique list of HTML paths. links is a
mapping of build path to a one-pass iterable of canonical paths directly
used by it. Its keys are all existing files. changed is a one-pass iterable
of paths, including possible missing or removed assets. Walk backwards from
all changed paths through their consumers. Report existing HTML (.html or
.htm, case-insensitive) and stop a branch when reaching its first HTML page,
including a changed page itself. A deleted page is not a current page, so
continue through any remaining references to it. Cycles, shared dependencies
and chains longer than 2,000 edges must work. Do not mutate inputs or consult
the filesystem. Target linear graph traversal before sorting.
"""
def pages(links, changed):
    return sorted(src for src, deps in links.items()
                  if src.endswith('.html') and any(x in changed for x in deps))
