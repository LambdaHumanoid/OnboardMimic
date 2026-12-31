const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();function node(id){if(!nodes.has(id))nodes.set(id,{hidden:false,textContent:'',setAttribute(){},addEventListener(){},appendChild(){},remove(){}});return nodes.get(id)}
const observers=[];
const ctx={URL,AbortSignal,Date,Math,crypto:{randomUUID:()=> 'nonce'},clearInterval(){},setInterval(){},
 location:{origin:'http://om',protocol:'http:'},MutationObserver:class{constructor(fn){observers.push(fn)}observe(){}disconnect(){}},
 document:{documentElement:{lang:'zh-CN'},getElementById:id=>id==='collection-panel'?null:node(id),createElement:()=>node('iframe')},
 window:{addEventListener(){},removeEventListener(){}},
 fetch:async()=>({ok:true,json:async()=>({schema_version:1,lab_embed:{enabled:true,url:'http://lab/embed'}})})};
vm.runInNewContext(fs.readFileSync('onboardmimic/console/static/lab-embed.js','utf8'),ctx);
(async()=>{
 await new Promise(setImmediate);
 const api=ctx.window.onboardMimicLabEmbed;
 api.update({lab:{recording_supported:false,replay_supported:false,backend_label:'Anchor 1',supported_wbcs:[{label:'SONIC',versions:[{label:'v1.0'},{label:'v1.1'},{label:'low latency'}]}]}});
 assert.match(node('lab-placeholder-title').textContent,/^Anchor 1 目前不支持数采与回放$/);
 assert.match(node('lab-placeholder-detail').textContent,/^目前支持的 WBC 和版本：/);
 assert.equal(node('lab-embed-placeholder').hidden,false);assert.equal(node('lab-embed-container').hidden,true);
 assert.match(node('lab-placeholder-detail').textContent,/SONIC \(v1.0 \/ v1.1 \/ low latency\)/);
 ctx.document.documentElement.lang='en';observers.forEach(fn=>fn());assert.match(node('lab-placeholder-title').textContent,/does not currently support recording or replay/);
 api.update({lab:{recording_supported:true,replay_supported:true}});
 await new Promise(setImmediate);
 assert.equal(node('lab-embed-container').hidden,false);assert.equal(node('lab-embed-retry').hidden,false);
 console.log('Lab unsupported notice replaces iframe and restores on SONIC: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
