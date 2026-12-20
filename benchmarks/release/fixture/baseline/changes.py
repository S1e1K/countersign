def delta(before,after):
    gone=set(before)-set(after)
    fresh=set(after)-set(before)
    edited=sorted(k for k in before if k in after and after[k]!=before[k])
    old={}
    new={}
    for k in sorted(gone):old.setdefault(before[k],[]).append(k)
    for k in sorted(fresh):new.setdefault(after[k],[]).append(k)
    moved=[]
    for h in old.keys() & new.keys():
        if len(old[h])==1 and len(new[h])==1:
            a,b=old[h][0],new[h][0]
            moved.append((a,b))
            gone.remove(a)
            fresh.remove(b)
    return dict(edited=edited,removed=sorted(gone),added=sorted(fresh),moved=sorted(moved))
