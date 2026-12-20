import re
from urllib.parse import unquote
def target(page,href,mount="/"):
    path=href.strip(' ').split('#')[0].split('?')[0]
    if not path:return page
    if path.startswith('//') or re.match('[A-Za-z][A-Za-z0-9+.-]*:',path):return None
    if re.search('%(?![0-9a-fA-F]{2})|%2[fF]',path):return None
    try:
        path=unquote(path,errors='strict')
    except UnicodeDecodeError:return None
    if '\\' in path or '\0' in path:return None
    if path.startswith('/'):
        if not path.startswith(mount):return None
        stack=[]
        path=path[len(mount):]
    else:stack=page.split('/')[:-1]
    for part in path.split('/'):
        if part in ('','.'):continue
        if part=='..':
            if not stack:return None
            stack.pop()
        else:stack.append(part)
    if path.split('/')[-1] in ('','.','..'):stack.append('index.html')
    return '/'.join(stack)
