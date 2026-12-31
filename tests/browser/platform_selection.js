const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();function node(id){if(!nodes.has(id))nodes.set(id,{dataset:{},value:'',replaceChildren(...options){this.options=options;this.value=options.find(o=>o.selected)?.value||''},options:[]});return nodes.get(id)}
let confirm=false,requests=0,prompts=[];
const catalog={schema_version:1,selected:{robot_id:'unitree_g1',backend_id:'sonic'},switching:{supported:true},robots:[{id:'unitree_g1',label:'宇树G1'}],backends:['sonic','anchor1'].map(id=>({id,label:id})),pairs:['sonic','anchor1'].map(backend_id=>({robot_id:'unitree_g1',backend_id}))};
const ctx={AbortSignal,document:{getElementById:node,createElement:()=>({})},window:{confirm:message=>{prompts.push(message);return confirm}},fetch:async()=>({ok:true,json:async()=>structuredClone(catalog)}),setTimeout(){}};
vm.runInNewContext(fs.readFileSync('onboardmimic/console/static/platform.js','utf8'),ctx);
(async()=>{
 await new Promise(setImmediate);
 const api=ctx.window.onboardMimicPlatform;
 api.setSelectionHandler(async pair=>{requests++;catalog.selected={...pair}});
 api.update({mode:'onboard_real',state:'stopped',pids:[],robot_id:'unitree_g1',backend:'sonic',backend_switch:{supported:true}});
 assert.equal(node('wbc-select').options.length,2);assert.equal(nodes.has('platform-apply'),false);
 node('wbc-select').value='anchor1';await node('wbc-select').onchange();
 assert.equal(requests,0);assert.equal(node('wbc-select').value,'sonic');assert.match(prompts[0],/宇树G1/);
 confirm=true;node('wbc-select').value='anchor1';await node('wbc-select').onchange();
 assert.equal(requests,1);assert.equal(node('wbc-select').value,'anchor1');
 api.update({mode:'onboard_real',state:'active',pids:[1],robot_id:'unitree_g1',backend:'anchor1',backend_switch:{supported:true}});
 node('wbc-select').value='sonic';await node('wbc-select').onchange();assert.equal(requests,1);
 api.update({mode:'onboard_real',state:'stopped',pids:[],robot_id:'unitree_g1',backend:'anchor1',backend_switch:{supported:true}});
 api.setSelectionHandler(async()=>{throw Error('保护桥状态过期 / Bridge stale')});
 node('wbc-select').value='sonic';await node('wbc-select').onchange();
 assert.equal(node('platform-error').hidden,false);assert.equal(node('platform-error').textContent,'保护桥状态过期');
 assert.equal(node('wbc-select').value,'anchor1');
 api.setSelectionHandler(async pair=>{requests++;catalog.selected={...pair}});
 node('wbc-select').value='sonic';await node('wbc-select').onchange();
 assert.equal(requests,2);assert.equal(node('wbc-select').value,'sonic');assert.equal(node('platform-error').hidden,true);
 console.log('WBC selection, cancellation, active control, error recovery and reverse switch: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
