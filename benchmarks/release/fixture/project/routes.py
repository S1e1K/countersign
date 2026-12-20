"""Resolve a local link on a static site.

target(page, href, mount="/") -> canonical build path or None. page is a
normalized build-relative HTML file, mount starts and ends with '/' and
contains only clean directory names. href is a string. Strip surrounding
ASCII spaces, drop URL query and fragment before path decoding. Empty or
fragment/query-only paths mean this page. Skip external schemes, network
paths starting //, literal or decoded backslashes and NULs. Decode UTF-8
percent escapes exactly once (no form '+' conversion). Invalid escapes,
invalid UTF-8 and escapes that decode to '/' are invalid: return None.
A site-root absolute path must start with mount (case sensitive). Resolve
relative paths against the page's directory. Inside the mount, skip empty
and '.' segments and pop for '..', returning None if this leaves the build.
A final slash, '.' or '..' addresses a directory: append index.html. Other
names are files. Never read files or make requests.
"""
def target(page, href, mount="/"):
    return href.lstrip("/").split("#")[0]
