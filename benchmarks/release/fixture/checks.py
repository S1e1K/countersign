"""Held-out evaluator, same 12+12+12+4 allocation as the discovery task."""
import copy,json,sys
from pathlib import Path
from collections import UserDict
sys.path.insert(0,str(Path.cwd()))
import routes,changes,retest

P='p/q/page.html'
def route(items):
    for href,expected in items:
        assert routes.target(P,href,'/guide/')==expected
R=[
[('',P),('  #x ',P),('?x=1#id',P)],
[(' .. ', 'p/index.html'),('./.', 'p/q/index.html'),('%2e%2e','p/index.html')],
[('https://example.invalid/x',None),('//cdn.invalid/a',None),('mailto:x',None)],
[('a%zz',None),('abc%0',None),('%',None),('bad%ff',None)],
[('%2f',None),('x%5Cy',None),('\\a',None),('a%00z',None)],
[('a+b%23c.png?f=%', 'p/q/a+b#c.png'),('img%3F.svg#zzz','p/q/img?.svg')],
[('../../%e6%b5%b7.css','海.css'),('%252F.html','p/q/%2F.html')],
[('/guide/', 'index.html'),('/guide/a//b/../c','a/c')],
[('/guideX/file',None),('/GUIDE/file',None),('/guide/../guide/index.html',None)],
[('pic.jpg?x=1/2','p/q/pic.jpg'),('../p/','p/p/index.html')],
[('../../..',None),('../../%2E%2e/y',None),('../../a.html','a.html')],
[('one///two/../','p/q/one/index.html'),('/guide/././','index.html')]]
def change(b,a,add=None,rm=None,ed=None,mv=None):
    snap=copy.deepcopy((b,a))
    out=changes.delta(b,a)
    assert snap==(b,a) and type(out) is dict and out==dict(added=add or [],removed=rm or [],edited=ed or [],moved=mv or [])
C=[
({},{}),
({'b':'x'},{'b':'y'},[],[],['b']),
({'x':'2'},{'X':'2'},[],[],[],[('x','X')]),
({'a':'f','b':'f'},{'c':'f'},['c'],['a','b']),
({'c':'f'},{'a':'f','b':'f'},['a','b'],['c']),
({'a':'f','b':'f'},{'c':'f','d':'f'},['c','d'],['a','b']),
({'a':'f','k':'f'},{'k':'f','z':'f'},[],[],[],[('a','z')]),
({'a':'f','k':'f'},{'k':'g','z':'f'},[],[],['k'],[('a','z')]),
({'a':'f','b':'g'},{'a':'g','b':'f'},[],[],['a','b']),
({'z':'q','a':'w'},{'x':'q','b':'w'},[],[],[],[('a','b'),('z','x')]),
(UserDict({'雪':'Q'}),UserDict({'S':'q'}),['S'],['雪']),
({'q':'1','a':'2','Q':'3','b':'4'},{'c':'5','a':'6','A':'00','q':'9'},['A','c'],['Q','b'],['a','q'])]
def graph(links,changes,expected):
    snap=copy.deepcopy(links)
    out=retest.pages(links,changes)
    assert type(out) is list and out==expected and snap==links
def gen():
    assert retest.pages({'p.html':iter(['q','u']),'z.htm':iter(['q'])},iter(['z','q']))==['p.html','z.htm']
def deep():
    d={str(i):[str(i+1)] for i in range(3200)}
    d['deep.html']=['0']
    assert retest.pages(d,['3200'])==['deep.html']
G=[({},['deleted.html'],[]),({'p.html':[]},['p.html'],['p.html']),
   ({'p.html':['gone.html']},['gone.html'],['p.html']),
   ({'a.htm':['x'],'Z.HTmL':['x'],'d.xhtml':['x']},['x'],['Z.HTmL','a.htm']),
   ({'y.html':['p.html'],'p.html':['x']},['x'],['p.html']),
   ({'y.html':['p.html'],'p.html':['x']},['y.html','x'],['p.html','y.html']),
   ({'p.html':['x'],'x':['y'],'y':['x','z']},['z'],['p.html']),
   ({'p.html':['k','q'],'x':['k'],'q':['x']},['k','k'],['p.html']),
   ({'p.html':['a'],'q.html':['b'],'r.html':['c'],'c':['a','b']},['b','a'],['p.html','q.html','r.html']),
   ({'p.html':['x'],'q.htm':['y'],'x':['q.htm'],'y':['z']},['x','z'],['p.html','q.htm'])]
def flow(i):
    b={'img/x.jpg':'1','old.css':'a','p/p.html':'h','index.html':'i'}
    a=[{'img/x.jpg':'2'},{'new.css':'a'},{'p/p.html':'b'},{'index.html':'new'}][i]
    n=b|a
    if i==1:del n['old.css']
    d=changes.delta(b,n)
    links={'index.html':[routes.target('index.html','./p/p.html')],'p/p.html':[routes.target('p/p.html','../old.css?build=1')],'img/x.jpg':[]}
    if i!=1:links['old.css']=[routes.target('old.css','/site/img/x.jpg#ref','/site/')]
    if i==1:assert d['moved']==[('old.css','new.css')]
    affected=d['edited']+d['removed']+[o for o,new in d['moved']]
    assert retest.pages(links,affected)==(['index.html'] if i==3 else ['p/p.html'])
checks={}
cases=([('routes',route,(v,)) for v in R]+[('changes',change,v) for v in C]+[('retest',graph,v) for v in G]+
       [('retest',gen,()),('retest',deep,())]+[('flow',flow,(i,)) for i in range(4)])
counts={}
for s,fn,params in cases:
    counts[s]=counts.get(s,0)+1
    k=f'{s}-{counts[s]:02}'
    try:fn(*params);checks[k]=True
    except Exception:checks[k]=False
print(json.dumps(checks))
