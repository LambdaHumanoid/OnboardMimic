const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const nodes=new Map();function node(id){if(!nodes.has(id))nodes.set(id,{dataset:{},parentElement:{hidden:false},style:{},classList:{toggle(){}},setAttribute(){},addEventListener(){},append(){},replaceChildren(...v){this.children=v},querySelector:()=>node(Symbol()),textContent:''});return nodes.get(id)}
let poll,posts=[],alerts=[],reject=false,confirm=true;
let status={state:'stopped',robot:'G1',backend_label:'SONIC',epoch:'one',pids:[],capabilities:[],telemetry:{},sonic_model:{selected:'release',switch_available:true,options:[{id:'release',label:'v1.0',installed:true},{id:'sonic_v1_1',label:'v1.1',installed:true},{id:'low_latency',label:'low latency',installed:true}]}};
const ctx={console,Date,Math,crypto:{randomUUID:()=> 'test'},AbortSignal,setInterval(){},setTimeout:f=>poll=f,
 document:{body:node('body'),createElement:()=>node(Symbol()),getElementById:node,querySelectorAll:()=>[],addEventListener(){}},
 window:{confirm:message=>{alerts.push(message);return confirm},addEventListener(){},onboardMimicPlatform:{update(){}}},
 fetch:async(url,options)=>{
  if(url==='/api/session')return {ok:true,json:async()=>({token:'token'})};
  if(options?.method==='POST'){
   const body=JSON.parse(options.body);posts.push(body);assert.equal(body.action,'select_wbc_version');
   if(reject)return {ok:false,status:409,json:async()=>({error:'切换失败'})};
   status={...status,epoch:'two',sonic_model:{...status.sonic_model,selected:body.model}};
  }
  return {ok:true,json:async()=>status};
 }};
node('calibration-toggle').setAttribute=function(k,v){this[k]=v};
node('calibration-toggle').getAttribute=function(k){return this[k]};
node('planner-panel').querySelectorAll=()=>[];
ctx.window.skyPanel={update(){}};
ctx.location={pathname:'/real'};
ctx.document.documentElement={lang:'zh-CN'};
vm.runInNewContext(fs.readFileSync('onboardmimic/console/static/app.js','utf8'),ctx);
(async()=>{
 await new Promise(setImmediate);
 assert.equal(node('sonic-model').disabled,false);
 confirm=false;node('sonic-model').value='sonic_v1_1';await node('sonic-model').onchange();
 assert.equal(posts.length,0);assert.equal(node('sonic-model').value,'release');alerts=[];confirm=true;
 node('sonic-model').value='sonic_v1_1';await node('sonic-model').onchange();
 assert.equal(posts.length,1);assert.equal(posts[0].model,'sonic_v1_1');
 assert.equal(node('sonic-model').value,'sonic_v1_1');
 assert.match(node('message').textContent,/版本已切换/);
 node('sonic-model').value='low_latency';await node('sonic-model').onchange();
 assert.equal(posts.length,2);assert.equal(posts[1].model,'low_latency');
 assert.equal(node('sonic-model').value,'low_latency');
 assert.deepEqual(alerts,['确认切换到 G1 的 SONIC WBC · v1.1？切换不会启动机器人。','确认切换到 G1 的 SONIC WBC · low latency？切换不会启动机器人。']);
 ctx.window.onboardMimicI18n={t:()=> 'Switched to {wbc} WBC, version {version}, for the {robot} robot'};
 node('sonic-model').value='release';await node('sonic-model').onchange();
 assert.equal(alerts[2],'Switched to SONIC WBC, version v1.0, for the G1 robot');
 reject=true;node('sonic-model').value='sonic_v1_1';await node('sonic-model').onchange();
 assert.equal(alerts.length,4);assert.equal(node('sonic-model').value,'release');
 await poll();assert.equal(alerts.length,4);
 status={...status,state:'prepared',sonic_model:{...status.sonic_model,switch_available:false}};
 await poll();assert.equal(node('sonic-model').disabled,true);
 status={...status,capabilities:['pose'],input_modes:[{id:'planner',label:'站立',role:'standing'},{id:'pose',label:'Pose'}]};
 await poll();
 assert.equal(node('planner-tab').hidden,false);
 assert.equal(node('planner-tab').textContent,'站立');
 assert.equal(node('select-planner').textContent,'返回站立');
 assert.equal(node('speed').disabled,true);
 const savedModel=status.sonic_model;
 status={...status,sonic_model:null,wbc_version:null};await poll();
 assert.equal(node('sonic-model').parentElement.hidden,false);
 assert.equal(node('sonic-model').disabled,true);
 assert.equal(node('sonic-model').children[0].textContent,'无其他版本');
 status={...status,sonic_model:savedModel};await poll();
 assert.equal(node('sonic-model').children.length,3);
 assert.equal(node('sonic-model').value,savedModel.selected);
 status={...status,input_calibration_supported:false,input_calibration_available:false};await poll();
 assert.equal(node("calibration-panel").hidden,true);
 assert.equal(node("calibrate-input").hidden,true);
 status={...status,input_calibration_supported:true,input_calibration_available:true,input_mode:'planner',state:'stopped',pids:[]};
 await poll();assert.equal(node('calibrate-input').disabled,false);
 assert.equal(node('calibrate-input').textContent,'校准人体追踪');
 assert.equal(node('calibration-body').hidden,false);
 assert.equal(node('calibration-toggle').hidden,true);
 status.input_calibration_stage='preset';await poll();
 assert.equal(node('calibration-body').hidden,true);
 assert.equal(node('calibration-toggle').hidden,false);
 assert.match(node('pico-state').textContent,/使用内置标定/);
 status.input_calibration_stage='saved';await poll();
 assert.equal(node('calibration-body').hidden,true);
 assert.equal(node('calibration-toggle').hidden,false);
 node('calibration-toggle').onclick();await poll();
 assert.equal(node('calibration-body').hidden,false);
 assert.equal(node('calibrate-input').textContent,'重新标定');
 status.input_calibration_stage='capturing';await poll();
 assert.equal(node('calibrate-input').disabled,true);
 status.input_calibration_stage='saved';await poll();
 assert.equal(node('calibration-body').hidden,true);
 for(const phase of ['prepared','active']){
  status={...status,state:phase,pids:[123]};await poll();
  assert.equal(node('calibrate-input').disabled,false);
 }
 status={...status,input_mode:'pose'};await poll();
 assert.equal(node('calibrate-input').disabled,true);
 assert.equal(node('calibrate-input').textContent,'返回站立后可校准');
 status={...status,input_mode:'planner',mode_switch_pending:true};await poll();
 assert.equal(node('calibrate-input').disabled,true);
 status={...status,mode_switch_pending:false,input_calibration_available:false};await poll();
 assert.equal(node('calibrate-input').disabled,true);
 console.log('SONIC model selection: one authenticated request, acknowledged value, no launch, control lock: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
