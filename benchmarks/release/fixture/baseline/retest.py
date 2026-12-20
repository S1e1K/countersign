from collections import defaultdict
def pages(links,changed):
    back=defaultdict(list)
    for src,refs in links.items():
        for ref in refs:back[ref].append(src)
    active=list(changed)
    marked=set()
    found=[]
    while active:
        node=active.pop()
        if node in marked:continue
        marked.add(node)
        if node in links and node.lower().endswith(('.htm','.html')):
            found.append(node)
        else:active.extend(back[node])
    return sorted(found)
