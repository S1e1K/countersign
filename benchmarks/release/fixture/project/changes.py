"""Compare two manifest mappings of canonical path -> opaque digest string.

delta(before, after) returns a plain dict of exactly four lists:
added and removed (paths), edited (same path, different digest), moved
((old_path, new_path) tuples). Pair moves by equal content only amongst
removed and added paths, AFTER excluding all common paths. A move must be
unambiguous: exactly one removed and exactly one added path for that digest.
Leave all other candidates in added / removed; never count moves twice.
Treat names and digests as case-sensitive. Sort all lists in normal ascending
Python order. Never mutate inputs, even if before and after are the same.
"""
def delta(before, after):
    return dict(added=list(set(after)-set(before)),
                removed=list(set(before)-set(after)),edited=[],moved=[])
