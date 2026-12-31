const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map(),arcs=[];let nextPoll,requests=0,reply;
const ctx2d=new Proxy({arc(...args){arcs.push(args)}},{get(o,k){return k in o?o[k]:()=>{}}});
function node(id){
 if(!nodes.has(id))nodes.set(id,{style:{},clientWidth:600,clientHeight:330,
  append(){},addEventListener(){},setAttribute(k,v){this[k]=v},getClientRects(){return [1]},
  querySelector:node,querySelectorAll(){return []},getContext(){return ctx2d}});
 return nodes.get(id);
}
const context={document:{hidden:false,querySelector:node,createElement:node,head:node('head'),addEventListener(){}},
 devicePixelRatio:1,performance:{now:()=>100},AbortController,
 setTimeout(fn,delay){if(delay===100)nextPoll=fn;return 1},clearTimeout(){},setInterval(){},
 ResizeObserver:class{observe(){}},fetch:async(url,opts)=>{
  requests++;assert.equal(url,'/api/pico/skeleton');assert.equal(opts.method,undefined);
  return {ok:true,json:async()=>reply};
 }};
const raw=Array.from({length:24},()=>[0,0,0,0,0,0,1]);raw[15][1]=1;
reply={available:true,source:'pico_raw',body_hz:82,joints:raw};
vm.runInNewContext(fs.readFileSync('onboardmimic/inputs/pico/static/pico-skeleton.js','utf8'),context);
(async()=>{
 await new Promise(setImmediate);
 assert.match(node('#pico-preview-title').textContent,/PICO/);
 assert.match(node('#pico-preview-rate').textContent,/82.0 Hz/);
 assert.equal(arcs.length,22);assert(arcs.some(a=>a[2]===9&&a[1]<40),'Y-up PICO head is above pelvis');
 const smpl=Array.from({length:24},()=>[0,0,0]);smpl[15][2]=1;arcs.length=0;
 reply={available:true,source:'sonic_smpl',frame_index:3,delivery:'published',joints:smpl};
 await nextPoll();assert.equal(arcs.length,24);assert(arcs.some(a=>a[2]===9&&a[1]<40),'Z-up SMPL head is above pelvis');
 assert.match(node('#pico-preview-title').textContent,/SONIC/);
 reply={available:false,source:'pico_raw',reason:'姿态已断流'};arcs.length=0;
 await nextPoll();assert.equal(arcs.length,0);assert.equal(node('.pico-empty').hidden,false);
 assert.equal(requests,3);console.log('PICO/SMPL source switching, coordinate axes, stale clearing and read-only polling: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
