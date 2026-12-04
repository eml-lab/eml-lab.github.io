"""Small browser adapter for the subset of Dash used by the supplied dashboard."""
class Component:
    def __init__(self, namespace, name, *args, **props):
        self.namespace, self.name, self.props = namespace, name, props
        if args: self.props['children'] = args[0] if len(args)==1 else list(args)
    def to_plotly_json(self):
        return {'namespace':self.namespace,'type':self.name,'props':self.props}
class Namespace:
    def __init__(self,name): self.name=name
    def __getattr__(self,k): return lambda *a,**kw: Component(self.name,k,*a,**kw)
html=Namespace('html'); dcc=Namespace('dcc'); dash_table=Namespace('dash_table')
ALL='__ALL__'
class Dependency:
    def __init__(self,component_id,component_property,**kw):
        self.id=component_id; self.prop=component_property
    def as_dict(self): return {'id':self.id,'prop':self.prop}
class Input(Dependency): pass
class Output(Dependency): pass
class State(Dependency): pass
class NoUpdate:
    def to_plotly_json(self): return {'__no_update__':True}
no_update=NoUpdate()
class Context: triggered_id=None
ctx=Context()
class Patch:
    def __init__(self,ops=None,path=()): self.ops=[] if ops is None else ops; self.path=path
    def __getitem__(self,key): return Patch(self.ops, self.path+(key,))
    def __setitem__(self,key,value): self.ops.append({'path':self.path+(key,), 'value':value})
    def to_plotly_json(self): return {'__patch__':self.ops}
import json
def key(outputs): return json.dumps([o.as_dict() for o in outputs],sort_keys=True,separators=(',',':'))
class Dash:
    def __init__(self,*a,**kw): self.callbacks={}
    def callback(self,*deps,**kw):
        def register(fn):
            outputs=[d for d in deps if isinstance(d,Output)]; inputs=[d for d in deps if isinstance(d,Input)]; states=[d for d in deps if isinstance(d,State)]
            k=key(outputs); self.callbacks[k]={'key':k,'outputs':[d.as_dict() for d in outputs],'inputs':[d.as_dict() for d in inputs],'states':[d.as_dict() for d in states],'initial':not kw.get('prevent_initial_call',False),'fn':fn}
            return fn
        return register
