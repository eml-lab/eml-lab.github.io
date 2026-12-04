'use strict';
const base='https://cdn.jsdelivr.net/pyodide/v0.29.3/full/';
let py;
const ready=(async()=>{
 importScripts(base+'pyodide.js');
 py=await loadPyodide({indexURL:base,stdout:msg=>console.debug(msg),stderr:msg=>console.warn(msg)});
 await py.loadPackage(['numpy','pandas','scipy','statsmodels','scikit-learn','matplotlib','micropip']);
 await py.runPythonAsync("import micropip\nawait micropip.install('openpyxl==3.1.5')");
 const manifest=await fetch('manifest.json').then(r=>{if(!r.ok)throw Error('manifest.json: '+r.status);return r.json()});
 const files=Promise.all(manifest.map(async path=>{const r=await fetch('python/'+path);if(!r.ok)throw Error(path+': '+r.status);const dest='/dashboard/'+path;py.FS.mkdirTree(dest.slice(0,dest.lastIndexOf('/')));py.FS.writeFile(dest,new Uint8Array(await r.arrayBuffer()));}));
 const vendor=fetch('vendor/plotly-python.zip').then(async r=>{if(!r.ok)throw Error('Plotly Python bundle: '+r.status);py.FS.mkdirTree('/dashboard-vendor');py.FS.writeFile('/plotly-python.zip',new Uint8Array(await r.arrayBuffer()));py.runPython("import zipfile\nwith zipfile.ZipFile('/plotly-python.zip') as z: z.extractall('/dashboard-vendor')");});
 await Promise.all([files,vendor]);
 py.runPython("import os, sys, json\nos.chdir('/dashboard')\nsys.path[:0]=['/dashboard','/dashboard-vendor']\nimport browser_bridge as bridge");
 postMessage({type:'ready'});
})().catch(e=>{postMessage({type:'fatal',error:String(e)});throw e});
// A single queue prevents simultaneous calls into the interpreter.
let queue=Promise.resolve();
onmessage=e=>{const {id,group,key,args,trigger}=e.data;queue=queue.then(async()=>{try{await ready;py.globals.set('request_json',JSON.stringify({group,key,args,trigger}));const result=py.runPython("request = json.loads(request_json)\nbridge.invoke(request['group'],request['key'],request['args'],request['trigger'])");postMessage({id,result:JSON.parse(result)});}catch(err){postMessage({id,error:String(err)});}})};
