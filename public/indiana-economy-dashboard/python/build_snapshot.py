import json
from pathlib import Path
from dash import ALL, Component, no_update
from browser_bridge import GROUPS, registry, ensure, encode
from shared.dashboard import build_dashboard
root=build_dashboard(); nodes={}
def canon(id): return json.dumps(id,sort_keys=True,separators=(',',':')) if isinstance(id,dict) else id
def walk(n):
    if isinstance(n,Component):
        if 'id' in n.props: nodes[canon(n.props['id'])]=n
        walk(n.props.get('children'))
    elif isinstance(n,(list,tuple)):
        for x in n: walk(x)
walk(root)
def matches(id):
    if isinstance(id,dict): return [n for n in nodes.values() if isinstance(n.props['id'],dict) and all(n.props['id'].get(k)==v or v==ALL and k in n.props['id'] for k,v in id.items())]
    return [nodes[id]]
def read(d):
    vals=[n.props.get(d['prop']) for n in matches(d['id'])]; return vals if isinstance(d['id'],dict) else vals[0]
def write(d,val):
    ns=matches(d['id']); vals=val if isinstance(d['id'],dict) else [val]
    for n,v in zip(ns,vals):
        if v is not no_update:n.props[d['prop']]=v
metadata=[]
for group in GROUPS:
    before=set(registry.callbacks); ensure(group)
    for key, cb in registry.callbacks.items():
        if key in before: continue
        metadata.append(dict({k:v for k,v in cb.items() if k!='fn'},group=group))
        if cb['initial']:
            result=cb['fn'](*[read(d) for d in cb['inputs']+cb['states']]); results=[result] if len(cb['outputs'])==1 else result
            for d,v in zip(cb['outputs'],results): write(d,v)
print('Nodes',len(nodes),'callbacks',len(metadata))
Path('../snapshot.json').write_text(encode({'layout':root,'callbacks':metadata}),encoding='utf8')
