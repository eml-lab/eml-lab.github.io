'use strict';
(function(){
const h=React.createElement;
const canonical=id=>typeof id==='string'?id:JSON.stringify(id,Object.keys(id).sort());
const copy=x=>JSON.parse(JSON.stringify(x));
const isNode=x=>x&&typeof x==='object'&&x.namespace&&x.type&&x.props;
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const matches=(pattern,id)=>typeof pattern==='string'?pattern===id:typeof id==='object'&&id!==null&&Object.keys(pattern).every(k=>k in id&&(pattern[k]==='__ALL__'||pattern[k]===id[k]));
const store=new Map();let app,worker,workerReady=false,fatal=null,serial=Promise.resolve(),sequence=0;const pending=new Map();let callbacks=[];
function init(n){if(Array.isArray(n))n.forEach(init);else if(isNode(n)){if(n.props.id!==undefined)store.set(canonical(n.props.id),{...n.props});init(n.props.children);}}
const nodes=d=>Array.from(store.values()).filter(p=>matches(d.id,p.id));
function value(d){const v=nodes(d).map(p=>p[d.prop]===undefined?null:p[d.prop]);return typeof d.id==='string'?v[0]:v;}
function paint(){if(app)app.forceUpdate();}
function rawSet(id,prop,val){const p=store.get(canonical(id));if(!p)return false;if(val&&val.__no_update__)return false;if(val&&val.__patch__){let base=copy(p[prop]);for(const op of val.__patch__){let a=base;for(const k of op.path.slice(0,-1))a=a[k];a[op.path[op.path.length-1]]=op.value;}val=base;}
 if(same(p[prop],val))return false;p[prop]=val;return true;}
// Fixed-MoM editor: these events change only the input table and horizon.
// All reference values are supplied by Python in the initial snapshot.
function editNonfarmLocally(id,prop,val){
 const monthClick=prop==='n_clicks'&&id?.type==='month';
 const cellEdit=id==='forecast-table'&&prop==='data_timestamp';
 const fill=id==='fill-event'&&prop==='data';
 if(!monthClick&&!cellEdit&&!fill)return false;
 const ref=store.get('nonfarm-editor-reference')?.data;
 const table=store.get('forecast-table');
 if(!Array.isArray(ref)||!ref.length||!Array.isArray(table?.data)||store.get('format')?.value!=='mom'||store.get('active-format')?.data!=='mom')return false;
 const end=monthClick?Number(id.index):Number(store.get('selected-end')?.data);
 if(!Number.isInteger(end)||end<0||end>=ref.length||table.data.length>ref.length)return false;
 const previous=store.get('saved-values')?.data||{};
 const saved={levels:{...(previous.levels||{})},mom:{...(previous.mom||{})}};
 const rows=table.data.map(row=>({...row}));
 const empty=v=>v===null||v===undefined||v==='';
 function difference(v,i){
  if(empty(v)||String(v).trim()==='')return '';
  const input=String(v).replace(/,/g,'').trim();
  if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(input))return '';
  const delta=Number(input)-ref[i].benchmark;
  if(!Number.isFinite(delta))return '';
  return (delta<0?'-':'+')+Math.abs(delta).toFixed(4);
 }
 // Preserve visible edits before changing the horizon, including deletions.
 rows.forEach((row,i)=>{
  if(empty(row.value))delete saved.mom[String(i)];
  else saved.mom[String(i)]=row.value;
 });
 if(fill){
  const source=val?.source,target=val?.target;
  if(Number.isInteger(source)&&Number.isInteger(target)&&source>=0&&target>=0&&source<rows.length&&target<rows.length&&!empty(rows[source].value)){
   const v=rows[source].value;
   for(let i=Math.min(source,target);i<=Math.max(source,target);i++){
    rows[i].value=v;saved.mom[String(i)]=v;
   }
  }
 }
 if(monthClick){
  const displayed=ref.slice(0,end+1).map((r,i)=>{
   const v=saved.mom[String(i)]??null;
   return {month:r.month,spf:r.spf,value:v,difference:difference(v,i)};
  });
  rawSet('forecast-table','data',displayed);
  rawSet('selected-end','data',end);
  ref.forEach((r,i)=>rawSet({type:'month',index:i},'className',i<=end?'month-button selected':'month-button'));
  rawSet('selection-summary','children',`${ref[0].long_month} - ${ref[end].long_month} - ${end+1} months`);
 }else{
  rows.forEach((row,i)=>{row.difference=difference(row.value,i);});
  rawSet('forecast-table','data',rows);
 }
 rawSet('saved-values','data',saved);
 return true;
}
function emit(id,prop,val){
 rawSet(id,prop,val);
 // Bypass the worker queue for editor events, even while Python initializes.
 if(editNonfarmLocally(id,prop,val)){paint();return;}
 paint();enqueue([{id,prop,val}]);
}
function send(cb,args,trigger){return new Promise((resolve,reject)=>{if(fatal){reject(Error(fatal));return;}const id=++sequence;pending.set(id,{resolve,reject});worker.postMessage({id,group:cb.group,key:cb.key,args,trigger});});}
function startWorker(){worker=new Worker('worker.js');worker.onmessage=e=>{const m=e.data;if(m.type==='ready'){workerReady=true;paint();return;}if(m.type==='fatal'){fatal=m.error;for(const p of pending.values())p.reject(Error(fatal));pending.clear();paint();return;}const p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.reject(Error(m.error)):p.resolve(m.result);}};worker.onerror=e=>{fatal=e.message||'Python worker failed';for(const p of pending.values())p.reject(Error(fatal));pending.clear();paint();};}
function enqueue(changes){serial=serial.then(()=>process(changes)).catch(e=>{app.error=String(e);paint();});}
function local(cb,trigger){if(cb.group==='navigation'){const page=store.get('dashboard-variable').value.replaceAll('_','-')+'-page';return cb.outputs.map(d=>d.id===page?{}:{display:'none'});}if(cb.outputs.length===1&&cb.outputs[0].prop==='style'){const g=value(cb.inputs[0]);return [g===(cb.outputs[0].id.includes('state-controls')?'state':'county')?{}:{display:'none'}];}return null;}
async function process(changes){const seen=new Set();let queue=changes.slice();while(queue.length){const current=queue.shift();for(const cb of callbacks){if(!cb.inputs.some(d=>d.prop===current.prop&&matches(d.id,current.id)))continue;
 const signature=cb.key+'|'+canonical(current.id)+'|'+current.prop;if(seen.has(signature))continue;seen.add(signature);
 const args=cb.inputs.concat(cb.states).map(d=>('val' in current&&d.prop===current.prop&&typeof d.id==='string'&&matches(d.id,current.id))?current.val:value(d));let result=local(cb,current.id);if(!result){app.busy++;paint();try{result=await send(cb,args,current.id);}finally{app.busy--;paint();}}
 cb.outputs.forEach((d,i)=>{const targets=nodes(d);const vals=typeof d.id==='string'?[result[i]]:result[i];targets.forEach((p,j)=>{if(rawSet(p.id,d.prop,vals[j]))queue.push({id:p.id,prop:d.prop});});});paint();}}
}
// Navigation should not be delayed by the worker's computation queue.
function choose(id,v){if(id==='dashboard-variable'){rawSet(id,'value',v);const cb=callbacks.find(c=>c.group==='navigation');local(cb,id).forEach((s,i)=>rawSet(cb.outputs[i].id,'style',s));paint();}else{if(typeof id==='string'&&id.endsWith('-geography')){rawSet(id,'value',v);for(const cb of callbacks.filter(c=>c.inputs.some(d=>d.id===id)&&c.outputs.length===1&&c.outputs[0].prop==='style')){rawSet(cb.outputs[0].id,'style',local(cb,id)[0]);}paint();}emit(id,'value',v);}}
class Graph extends React.Component{
 componentDidMount(){this.draw();this.observer=new ResizeObserver(()=>this.resize());this.observer.observe(this.el);}
 componentDidUpdate(prev){if(prev.figure!==this.props.figure)this.draw();this.resize();}
 componentWillUnmount(){this.observer.disconnect();if(this.el&&this.el._fullLayout)Plotly.purge(this.el);}
 resize(){if(this.el&&this.el._fullLayout&&this.el.offsetWidth>0)Plotly.Plots.resize(this.el).catch(()=>{});}
 draw(){const p=this.props;if(!p.figure||!this.el||!this.el.offsetWidth||this.drawing)return;this.drawing=true;const f=copy(p.figure);Plotly.react(this.el,f.data||[],f.layout||{},{...p.config,responsive:true}).then(()=>{if(!this.bound){this.bound=true;this.el.on('plotly_click',e=>{if(this.props.id.endsWith('-county-map'))emit(this.props.id,'clickData',{points:e.points.map(x=>({location:x.location}))});});}}).catch(e=>{app.error=String(e);paint();}).finally(()=>{this.drawing=false;if(this.props.figure!==p.figure)this.draw();});}
 render(){return h('div',{id:this.props.id,style:{width:'100%',...this.props.style},ref:e=>{this.el=e}});}
}
// Hidden graphs receive their first render on becoming visible.
Graph.prototype.resize=function(){if(!this.el||!this.el.offsetWidth)return;if(!this.el._fullLayout){this.draw();return;}const width=this.el.offsetWidth;if(width!==this.lastWidth){this.lastWidth=width;Plotly.Plots.resize(this.el).catch(()=>{});}};
class Dropdown extends React.Component{
 constructor(p){super(p);this.state={q:'',open:false};}
 render(){const p=this.props;const id=p.id;if(!p.searchable)return h('div',{className:'dash-dropdown native-dropdown',id},h('select',{value:p.value||'',onChange:e=>choose(id,e.target.value)},p.options.map(o=>h('option',{key:o.value,value:o.value},o.label))));
 const opts=p.options.filter(o=>String(o.label).toLowerCase().includes(this.state.q.toLowerCase()));return h('div',{className:'dash-dropdown native-dropdown',id},h('input',{placeholder:p.placeholder,value:this.state.q,onFocus:()=>this.setState({open:true}),onBlur:()=>setTimeout(()=>this.setState({open:false}),120),onChange:e=>this.setState({q:e.target.value,open:true}),onKeyDown:e=>{if(e.key==='Enter'&&opts.length){e.preventDefault();this.select(opts[0]);}if(e.key==='Escape')this.setState({open:false});}}),this.state.q&&h('button',{className:'clear',onClick:()=>this.setState({q:'',open:false})},'Ã—'),this.state.open&&h('div',{className:'options'},opts.length?opts.map(o=>h('button',{key:o.value,onMouseDown:e=>e.preventDefault(),onClick:()=>this.select(o)},o.label)):h('span',null,'No results')));}
 select(o){this.setState({q:'',open:false});emit(this.props.id,'value',o.value);}
}
class Spreadsheet extends React.Component{
 constructor(p){super(p);this.state={selected:null,editing:null,draft:'',preview:null};this.outside=e=>{if(this.el&&!this.el.contains(e.target))this.setState({selected:null});};}
 componentDidMount(){document.addEventListener('mousedown',this.outside);}componentWillUnmount(){document.removeEventListener('mousedown',this.outside);}
 commit(){const i=this.state.editing;if(i===null)return;const rows=copy(this.props.data);if(rows[i]){rows[i].value=this.state.draft===''?null:this.state.draft;rawSet('forecast-table','data',rows);emit('forecast-table','data_timestamp',Date.now());}this.setState({editing:null});}
 fill(e,i){e.preventDefault();e.stopPropagation();let target=i;const move=ev=>{const cell=document.elementFromPoint(ev.clientX,ev.clientY)?.closest('#forecast-table td[data-dash-column="value"]');if(cell){target=Number(cell.dataset.dashRow);this.setState({preview:[Math.min(i,target),Math.max(i,target)]});}};const done=()=>{window.removeEventListener('mousemove',move);window.removeEventListener('mouseup',done);window.removeEventListener('blur',cancel);this.setState({preview:null});if(target!==i)emit('fill-event','data',{source:i,target,nonce:Date.now()});};const cancel=()=>{target=i;done();};window.addEventListener('mousemove',move);window.addEventListener('mouseup',done);window.addEventListener('blur',cancel);}
 render(){const p=this.props;return h('div',{id:p.id,className:'native-data-table',ref:el=>this.el=el},h('table',null,h('thead',null,h('tr',null,p.columns.map(c=>h('th',{key:c.id,style:{...p.style_header,width:({month:'18%',spf:'25%',value:'28%',difference:'29%'})[c.id]}},c.name)))),h('tbody',null,p.data.map((r,i)=>h('tr',{key:i},p.columns.map(c=>{const editable=c.id==='value',selected=editable&&this.state.selected===i,editing=editable&&this.state.editing===i,preview=editable&&this.state.preview&&i>=this.state.preview[0]&&i<=this.state.preview[1],style=(p.style_cell_conditional||[]).find(x=>x.if.column_id===c.id)||{};const {if:ignored,...cellStyle}=style;return h('td',{key:c.id,'data-dash-row':i,'data-dash-column':c.id,className:['dash-cell',selected?'cell--selected':'',preview?'fill-preview':'',r.value!==null&&r.value!==''?'has-forecast-value':''].join(' '),style:cellStyle,tabIndex:editable?0:undefined,onClick:editable?()=>this.setState({selected:i}):undefined,onDoubleClick:editable?()=>this.setState({selected:i,editing:i,draft:r.value??''}):undefined,onKeyDown:editable&&!editing?e=>{if(e.key==='Enter'){e.preventDefault();this.setState({editing:i,draft:r.value??''});}else if(e.key==='Delete'||e.key==='Backspace'){const rows=copy(p.data);rows[i].value=null;rawSet(p.id,'data',rows);emit(p.id,'data_timestamp',Date.now());}else if(e.key.length===1&&!e.ctrlKey&&!e.metaKey){e.preventDefault();this.setState({editing:i,draft:e.key});}}:undefined,onPaste:editable&&!editing?e=>{e.preventDefault();const vals=e.clipboardData.getData('text').trim().split(/\r?\n/);const rows=copy(p.data);vals.forEach((v,k)=>{if(rows[i+k])rows[i+k].value=v.split('\t')[0];});rawSet(p.id,'data',rows);emit(p.id,'data_timestamp',Date.now());}:undefined},editing?h('input',{autoFocus:true,value:this.state.draft,onChange:e=>this.setState({draft:e.target.value}),onBlur:()=>this.commit(),onKeyDown:e=>{if(e.key==='Enter'){e.preventDefault();this.commit();}if(e.key==='Escape'){e.preventDefault();this.setState({editing:null});}}}):r[c.id],editable&&!editing&&r.value!==null&&r.value!==''&&h('span',{className:'forecast-fill-handle',title:'Drag to copy this value to other months',onMouseDown:e=>this.fill(e,i)}));}))))));}
}
function render(n,key){if(Array.isArray(n))return n.map((x,i)=>render(x,i));if(!isNode(n))return n===null||n===undefined?null:String(n);const p=n.props.id!==undefined?store.get(canonical(n.props.id))||n.props:n.props;const id=p.id!==undefined?canonical(p.id):undefined;const base={key,id,className:p.className,style:p.style,title:p.title,role:p.role};if(n.namespace==='html'){if(n.type==='Button'){base.onClick=()=>emit(p.id,'n_clicks',(p.n_clicks||0)+1);base.disabled=app.busy>0&&/^(run|.*-run)$/.test(id);}return h(n.type.toLowerCase(),base,render(p.children));}
 switch(n.type){case 'Store':return null;case 'Loading':return h('div',base,render(p.children));case 'Graph':return h(Graph,{...p,key});case 'Dropdown':return h(Dropdown,{...p,key});case 'RadioItems':return h('div',base,p.options.map(o=>h('label',{key:o.value},h('input',{type:'radio',name:id,checked:p.value===o.value,onChange:()=>choose(p.id,o.value)}),o.label)));case 'Input':return h('input',{...base,type:p.type||'text',value:p.value??'',onChange:e=>{rawSet(p.id,'value',e.target.value);paint();}});case 'DataTable':return h(Spreadsheet,{...p,key});default:return h('div',base,render(p.children));}}
class Dashboard extends React.Component{constructor(p){super(p);app=this;this.busy=0;this.error=null;}render(){return h('div',null,render(this.props.layout),this.busy>0&&h('div',{className:'native-status',role:'status',style:{position:'fixed',right:12,bottom:12,background:'white',padding:'8px 12px',border:'1px solid #e2e8f0',borderRadius:6,zIndex:2000}},workerReady?'Updating forecastâ€¦':'Initializing forecasting engineâ€¦'),(fatal||this.error)&&h('div',{role:'alert',className:'native-error'},fatal||this.error));}}
fetch('snapshot.json').then(r=>{if(!r.ok)throw Error(r.status);return r.json();}).then(s=>{callbacks=s.callbacks;init(s.layout);ReactDOM.render(h(Dashboard,{layout:s.layout}),document.getElementById('indiana-dashboard'));startWorker();}).catch(e=>document.getElementById('indiana-dashboard').textContent='Dashboard could not be loaded: '+e);
})();