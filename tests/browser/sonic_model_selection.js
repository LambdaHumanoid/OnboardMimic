const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();function node(id){if(!nodes.has(id))nodes.set(id,{dataset:{},style:{},classList:{toggle(){}},setAttribute(){},addEventListener(){},append(){},replaceChildren(...v){this.children=v},querySelector:()=>node(Symbol()),textContent:''});return nodes.get(id)}
let poll,posts=[],alerts=[],reject=false;
let status={state:'stopped',robot:'G1',backend_label:'SONIC',epoch:'one',pids:[],capabilities:[],telemetry:{},sonic_model:{selected:'release',switch_available:true,options:[{id:'release',label:'v1.0',installed:true},{id:'sonic_v1_1',label:'v1.1',installed:true},{id:'low_latency',label:'low latency',installed:true}]}};
const ctx={console,Date,Math,crypto:{randomUUID:()=> 'test'},AbortSignal,setInterval(){},setTimeout:f=>poll=f,
 document:{body:node('body'),createElement:()=>node(Symbol()),getElementById:node,querySelectorAll:()=>[],addEventListener(){}},
 window:{alert:message=>alerts.push(message),addEventListener(){},onboardMimicPlatform:{update(){}}},
 fetch:async(url,options)=>{
  if(url==='/api/session')return {ok:true,json:async()=>({token:'token'})};
  if(options?.method==='POST'){
   const body=JSON.parse(options.body);posts.push(body);assert.equal(body.action,'select_sonic_model');
   if(reject)return {ok:false,status:409,json:async()=>({error:'切换失败'})};
   status={...status,epoch:'two',sonic_model:{...status.sonic_model,selected:body.model}};
  }
  return {ok:true,json:async()=>status};
 }};
vm.runInNewContext(fs.readFileSync('onboardmimic/console/static/app.js','utf8'),ctx);
(async()=>{
 await new Promise(setImmediate);
 assert.equal(node('sonic-model').disabled,false);
 node('sonic-model').value='sonic_v1_1';await node('sonic-model').onchange();
 assert.equal(posts.length,1);assert.equal(posts[0].model,'sonic_v1_1');
 assert.equal(node('sonic-model').value,'sonic_v1_1');
 assert.match(node('message').textContent,/版本已切换/);
 node('sonic-model').value='low_latency';await node('sonic-model').onchange();
 assert.equal(posts.length,2);assert.equal(posts[1].model,'low_latency');
 assert.equal(node('sonic-model').value,'low_latency');
 assert.deepEqual(alerts,['已切换到 G1 本体的 v1.1 版本的 SONIC WBC','已切换到 G1 本体的 low latency 版本的 SONIC WBC']);
 ctx.window.onboardMimicI18n={t:()=> 'Switched to {wbc} WBC, version {version}, for the {robot} robot'};
 node('sonic-model').value='release';await node('sonic-model').onchange();
 assert.equal(alerts[2],'Switched to SONIC WBC, version v1.0, for the G1 robot');
 reject=true;node('sonic-model').value='sonic_v1_1';await node('sonic-model').onchange();
 assert.equal(alerts.length,3);assert.equal(node('sonic-model').value,'release');
 await poll();assert.equal(alerts.length,3);
 status={...status,state:'prepared',sonic_model:{...status.sonic_model,switch_available:false}};
 await poll();assert.equal(node('sonic-model').disabled,true);
 console.log('SONIC model selection: one authenticated request, acknowledged value, no launch, control lock: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
