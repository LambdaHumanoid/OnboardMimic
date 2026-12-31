(()=>{
 const $=id=>document.getElementById(id),held=new Map(),client=crypto.randomUUID?crypto.randomUUID():Math.random().toString(36).slice(2);
 let seq=0,token='',state={},ready=false,last=0,busy=false,commandBusy=false,tab='planner',localMessage='',messageScope='',pollError='',commandRevision=0;
 let voiceBusy=false;
 const mobileSuffix=location.pathname.endsWith('/remote')?'/remote':'';
 function syncRoute(){
   const path=(tab==='skydive'?'/sim':'/real')+mobileSuffix;
   if(location.pathname!==path)history.replaceState(history.state,'',path+location.search+location.hash);
 }
 let initialView=true;
 function paintVoice(){const b=$('operation-voice');if(!b)return;const enabled=state.operation_voice?.enabled;b.disabled=voiceBusy||typeof enabled!=='boolean';b.checked=enabled===true;}
 if($('operation-voice'))$('operation-voice').onchange=async()=>{const enabled=$('operation-voice').checked;voiceBusy=true;paintVoice();try{state.operation_voice=await post('/api/operation-voice',{enabled})}catch(e){setMessage(e.message)}finally{voiceBusy=false;paintVoice()}};
 const scope=s=>JSON.stringify([s.epoch,s.pids,s.state,s.input_mode,s.mode_switch_pending,s.setup_available,s.setup_message]);
 function setMessage(text){localMessage=text;messageScope=scope(state);paintMessage();}
 function paintMessage(){ $('message').textContent=pollError||state.setup_error||state.prepare_block_reason||state.workflow_error||state.mode_switch_error||localMessage||plannerMessage()||state.setup_message||''; }
 const health=document.createElement('details');health.className='joint-health';
 health.innerHTML='<summary>关节温度 / Joints <span></span></summary><div class="joint-health-pop"><small>外壳 / 绕组 · Casing / Winding (°C)<br>逐关节预警线待核实 / Limits unverified · 红色表示设备故障 / Device fault</small><div class="joint-health-rows"></div></div>';
 document.body.append(health);
 const names=['左髋俯仰 / L hip pitch','左髋侧摆 / L hip roll','左髋旋转 / L hip yaw','左膝 / L knee','左踝俯仰 / L ankle pitch','左踝侧摆 / L ankle roll','右髋俯仰 / R hip pitch','右髋侧摆 / R hip roll','右髋旋转 / R hip yaw','右膝 / R knee','右踝俯仰 / R ankle pitch','右踝侧摆 / R ankle roll','腰旋转 / Waist yaw','腰侧摆 / Waist roll','腰俯仰 / Waist pitch','左肩俯仰 / L shoulder pitch','左肩侧摆 / L shoulder roll','左肩旋转 / L shoulder yaw','左肘 / L elbow','左腕滚转 / L wrist roll','左腕俯仰 / L wrist pitch','左腕旋转 / L wrist yaw','右肩俯仰 / R shoulder pitch','右肩侧摆 / R shoulder roll','右肩旋转 / R shoulder yaw','右肘 / R elbow','右腕滚转 / R wrist roll','右腕俯仰 / R wrist pitch','右腕旋转 / R wrist yaw'];
 const healthRows=names.map(name=>{const row=document.createElement('div'),label=document.createElement('span'),value=document.createElement('span');label.textContent=name;row.append(label,value);health.querySelector('.joint-health-rows').append(row);return {row,value}});
 function paintHealth(s){const h=s.joint_health,live=h?.fresh,rows=live?h.joints:[],alarms=(rows||[]).filter(j=>j.hot||j.fault).length;
 health.classList.toggle('alarm',alarms>0);health.querySelector('summary span').textContent=!live?'—':alarms?'⚠ '+alarms:'';
 healthRows.forEach(({row,value},i)=>{const j=rows?.[i],t=j?.temperature_c;row.classList.toggle('alarm',!!(j?.hot||j?.fault));value.textContent=[0,1].map(k=>Number.isFinite(j?.temperatures_c?.[k])?j.temperatures_c[k].toFixed(0):'—').join(' / ')+'°C'+(j?.fault?' ⚠ '+j.fault:'')});}
 health.addEventListener('keydown',e=>{if(!['Escape',' '].includes(e.key))e.stopPropagation()});
 const dirs=[...document.querySelectorAll('[data-move],[data-turn]')];
 const keys={w:{move:'forward'},arrowup:{move:'forward'},s:{move:'backward'},arrowdown:{move:'backward'},a:{move:'left'},arrowleft:{move:'left'},d:{move:'right'},arrowright:{move:'right'},q:{turn:'left'},e:{turn:'right'}};
 const labels={stopped:'尚未启动',loading:'加载控制器',preparing:'准备姿态中',prepared:'姿态已就绪',starting_policy:'正在接管',active:'控制器已运行',error:'控制器异常'};
 async function post(path,data,guard){if(!token||path==='/api/action'||(path==='/api/controller'&&data.action!=='estop')){const r=await fetch('/api/session',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('无法获取会话');token=(await r.json()).token}if(guard&&!guard())throw Error('Cancelled');const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Control-Token':token},body:JSON.stringify(data),signal:AbortSignal.timeout(5000)});const x=await r.json();if(!r.ok){if(r.status===403)token='';throw Error(x.error||'请求未确认')}return x}
 function paintHeld(){dirs.forEach(b=>b.classList.toggle('active',[...held.values()].some(x=>b.dataset.move?x.move===b.dataset.move:x.turn===b.dataset.turn)))}
 function plannerMessage(){
   if(state.backend!=='anchor1'||!ready||tab!=='planner')return '';
   const phase=state.planner_phase;
   const labels={warming:['Planner 正在预热','Planner warming up'],planning:['正在规划，请保持按键','Planning · keep holding'],
     walking:['正在执行行走或转向','Walking or turning'],settling:['正在回到站立','Returning to standing']};
   return labels[phase]?.[document.documentElement.lang==='en'?1:0]||'';
 }
 let motionRequest=0,speedEdited=false;
 async function send(stop=false){
   if(!stop&&(!ready||!held.size||busy))return;
   const revision=commandRevision,anchor=state.backend==='anchor1',request=++motionRequest;
   const data={client,seq:++seq};
   if(stop)data.stop=true;
   else{
     const input=$(anchor?'anchor-speed':'speed'),speed=Number(input.value);
     if(!input.value||!Number.isFinite(speed)||(anchor?![.3,.4,.5].includes(speed):speed<Number(input.min)||speed>Number(input.max))){
       release();setMessage('目标速度超出控制器范围');return
     }
     data.speed=speed;
     for(const v of held.values())Object.assign(data,v);
     busy=true;
   }
   try{
     await post('/api/control',data);
     if(revision!==commandRevision||request!==motionRequest)return;
     setMessage(anchor?'':stop?'已请求停止运动':'Planner 控制中');
   }catch(e){
     if(revision!==commandRevision||request!==motionRequest)return;
     held.clear();paintHeld();setMessage(e.message);
   }finally{if(!stop)busy=false}
 }
 function release(){document.querySelectorAll('[data-stick]').forEach(p=>{p._pointer=null;p.querySelector('.knob').style.transform=''});const had=held.size;held.clear();paintHeld();if(had)send(true)}
 function begin(id,v){if(!ready||tab!=='planner'||commandBusy)return;held.set(id,v);paintHeld();send()}
 function end(id){if(!held.delete(id))return;paintHeld();if(held.size)send();else send(true)}
 dirs.forEach(b=>{b.onpointerdown=e=>{if(e.pointerType!=='mouse'||e.button!==0)return;e.preventDefault();b.setPointerCapture(e.pointerId);begin('p'+e.pointerId,b.dataset.move?{move:b.dataset.move}:{turn:b.dataset.turn})};for(const event of ['pointerup','pointercancel','lostpointercapture'])b.addEventListener(event,e=>end('p'+e.pointerId))});

 document.querySelectorAll('[data-stick]').forEach(p=>{
  const id='stick-'+p.dataset.stick;
  function update(e){if(p._pointer!==e.pointerId)return;const r=p.getBoundingClientRect(),x=e.clientX-r.left-r.width/2,y=e.clientY-r.top-r.height/2,limit=r.width*.3,len=Math.hypot(x,y),scale=len>limit?limit/len:1;p.querySelector('.knob').style.transform=`translate(${x*scale}px,${y*scale}px)`;if(len<r.width*.12){end(id);return}const value=p.dataset.stick==='turn'?(Math.abs(x)<r.width*.12?null:{turn:x<0?'left':'right'}):{move:Math.abs(x)>Math.abs(y)?(x<0?'left':'right'):(y<0?'forward':'backward')};if(value)begin(id,value);else end(id)}
  p.onpointerdown=e=>{if(!ready||commandBusy||p._pointer!=null)return;e.preventDefault();p._pointer=e.pointerId;p.setPointerCapture(e.pointerId);update(e)};
  p.onpointermove=e=>{if(p._pointer===e.pointerId){e.preventDefault();update(e)}};
  for(const name of ['pointerup','pointercancel','lostpointercapture'])p.addEventListener(name,e=>{if(p._pointer!==e.pointerId)return;p._pointer=null;p.querySelector('.knob').style.transform='';end(id)});
  p.oncontextmenu=e=>e.preventDefault();
 });
 function render(s){if(messageScope!==scope(s))localMessage='';paintHealth(s);document.body.dataset.controllerState=s.state||"unavailable";window.onboardMimicPlatform.update(s);state=s;paintVoice();last=Date.now();const t=s.telemetry||{};ready=s.capabilities?.includes('planner')&&s.planner_control_allowed&&s.state==='active'&&s.input_mode==='planner'&&!s.mode_switch_pending&&t.fresh&&t.valid&&!t.faults?.length;if(!ready)release();dirs.forEach(b=>b.disabled=!ready||commandBusy);document.querySelectorAll('[data-stick]').forEach(p=>p.setAttribute('aria-disabled',String(!ready||commandBusy)));$('speed').disabled=!ready||held.size>0||commandBusy;if(Number.isFinite(s.max_speed))$('speed').max=s.max_speed;for(const mode of ['planner','pose','skydive'])$(mode+'-tab').hidden=s.input_modes?!s.input_modes.some(m=>m.id===mode):!s.capabilities?.includes(mode);if(!speedEdited&&Number.isFinite(s.default_speed))$('speed').value=s.default_speed;
 if($('calibrate-input')){const b=$('calibrate-input'),available=s.input_calibration_available===true&&s.input_mode!=='pose'&&!s.mode_switch_pending;b.hidden=!s.input_calibration_supported;const stage=s.input_calibration_stage,working=['pending','1','2','capturing'].includes(stage);
 const panel=$('calibration-panel'),toggle=$('calibration-toggle'),body=$('calibration-body');
 const saved=['saved','retained','preset'].includes(stage);
 panel.hidden=b.hidden||stage==='loading';
 toggle.hidden=!saved;
 if(panel.hidden||!saved)toggle.setAttribute('aria-expanded','false');
 body.hidden=saved&&toggle.getAttribute('aria-expanded')!=='true';
 b.disabled=commandBusy||!available||working;
 b.textContent=available?(working?'正在标定':stage==='saved'?'重新标定':stage==='retained'?'重新标定（已保留上次结果）':'校准人体追踪'):s.input_mode==='pose'||s.mode_switch_pending?'返回站立后可校准':'等待控制器就绪后可校准';}
 const hands=s.skydive?.hands, handNote=$('end-effector-pose');
 if(handNote){
   handNote.hidden=!Object.values(hands||{}).some(h=>h.trigger_enabled);
   if(!handNote.hidden){
     const t=(zh,en)=>document.documentElement.lang.startsWith('en')?en:zh;
     const text=h=>h?.error?t('异常','Fault'):!h?.ready?t('离线','Offline'):
       h.trigger_ready?t('就绪','Ready'):s.input_mode==='pose'?t('等待扳机松开或追踪','Waiting for release or tracking'):t('已连接','Connected');
     handNote.textContent=t('末端 · ','End effector · ')+t('左手 ','Left ')+text(hands.left)+' · '+t('右手 ','Right ')+text(hands.right)+
       t('。进入 Pose 后先松开扳机，再按下握合，松开张开。','. In Pose, release first, then squeeze to grasp and release to open.');
   }
 }
 const availableTabs=['planner','pose','skydive'].filter(name=>!$(name+'-tab').hidden);
 if(s.state&&availableTabs.length&&!availableTabs.includes(tab))$(availableTabs[0]+'-tab').click();
 window.skyPanel.update(s,commandBusy,command,post);
 document.querySelectorAll('.sonic-only').forEach(el=>el.hidden=s.backend!=='sonic');
 const standing=s.input_modes?.find(m=>m.id==='planner')?.role==='standing';
 const motionBricks=s.backend==='anchor1'&&!standing&&s.capabilities?.includes('planner');
 const shortcutHelp=$('shortcut-help');
 if(shortcutHelp){
   shortcutHelp.hidden=s.backend!=='anchor1';
   const target=standing?(document.documentElement.lang==='en'?'Standing':'站立'):'Planner';
   shortcutHelp.textContent=document.documentElement.lang==='en'?
     `Left X switches between Pose and ${target}, even when not recording. Right A starts or stops recording the current Lab task.`:
     `左手柄 X 切换 Pose / ${target}，无需数采。右手柄 A 开始或结束 Lab 当前任务的数采。`;
 }
 const speedInput=$('speed'),anchorSpeed=$('anchor-speed');
 speedInput.hidden=!!motionBricks;
 if(anchorSpeed){
   anchorSpeed.hidden=!motionBricks;
   anchorSpeed.disabled=!motionBricks||speedInput.disabled;
 }
 if(motionBricks)speedInput.disabled=true;
 $('planner-tab').textContent=standing?(document.documentElement.lang==='en'?'Standing':'站立'):'Planner';
 $('pose-help').textContent=standing?'站稳后对齐操作者与机器人姿态。追踪断流时请求返回站立，重连后需手动进入 Pose。':'进入前先停止并站稳，让操作者姿态与机器人对齐。断流会请求返回 Planner；重连不会自动接管。';
 $('select-planner').textContent=standing?'返回站立':'切回 Planner';
 $('pose-stop').textContent=standing?'停止遥操 · 返回站立':'停止遥操 · 返回 Planner';
 for(const selector of ['.speed','.controls','.sticks','.hint']){const el=$('planner-panel').querySelector(selector);if(el)el.hidden=standing}
 const title=$('planner-panel').querySelector('h2'),help=$('planner-panel').querySelector('.panel-heading p,.planner-description-column p');
 $('planner-panel').querySelectorAll('.planner-buttons-column,.planner-description-column p+p').forEach(el=>el.hidden=standing);
 if(title)title.textContent=standing?'站立待命':'行走与转向';
 if(help)help.textContent=standing?'保持直立，站稳后可进入 Pose。':'按住移动，松开停止。WASD / 方向键行走，Q / E 转向。';
 if(help&&motionBricks)help.textContent=document.documentElement.lang==='en'?
   'MotionBricks · Hold WASD or arrows to walk, Q/E to turn. Release to stand. Speed 0.3 / 0.4 / 0.5 m/s.':
   'MotionBricks · 按住 WASD 或方向键行走，Q / E 转向，松开回站立。速度可选 0.3 / 0.4 / 0.5 m/s。';
 window.onboardMimicLabEmbed?.update(s);
 const model=(s.wbc_version||s.sonic_model);const modelSelect=$('sonic-model');
 if(modelSelect?.parentElement)modelSelect.parentElement.hidden=false;
 if(modelSelect){
  const options=model?.options?.length?model.options:[{id:'',label:'无其他版本',installed:true}];const key=JSON.stringify(options);
  if(modelSelect.dataset.options!==key){modelSelect.replaceChildren(...options.map(item=>{const o=document.createElement('option');o.value=item.id;o.textContent=item.label+(item.installed?'':' · 未安装或未验证');o.setAttribute('data-i18n','');o.disabled=!item.installed;return o}));modelSelect.dataset.options=key}
  modelSelect.value=model?.selected||'';modelSelect.disabled=commandBusy||!model?.options?.length||!model?.switch_available;
  $('sonic-model-note').textContent=!model?'等待版本状态':model.switch_available?'选择版本后，下次准备姿态时加载':'停止控制器后可切换版本';
 }
 const protection=s.protection;const protectionNode=$('wbc-protection');if(protectionNode){const states={disarmed:'未启动',starting:'等待 WBC 运行',monitoring:'监测中',latched:'异常已锁存',intentional_stop:'主动停止',estop:'急停优先'};protectionNode.textContent=protection?('WBC 保护：仅监测 · '+(states[protection.state]||protection.state)+' · '+(protection.output_monitoring==='sequence_verified'?'指令序号监测已接入':'指令超时监测未接入')+' · 自动执行未启用'+(protection.last_event?' · '+protection.last_event.reason:'')+(protection.adapter_error?' · '+protection.adapter_error:'')):'WBC 保护：运行端未提供监测状态，自动执行未启用';}
 const execution=s.protection_executor;if(execution?.configured&&protectionNode){const phases={0:'等待触发',1:'正在收身',2:'动作时序结束',3:'动作已中止'};protectionNode.textContent='WBC 保护：'+(!execution.fresh?'等待连接':execution.estopped?'已停止':execution.armed?'已布防':execution.watching?'监测中，等待控制输出':phases[execution.phase]||'未布防')+(execution.braking_joints?' · 超速关节减速中':'')+(execution.error&&execution.fresh?' · '+execution.error:'');}
 $('connection').textContent=(s.mode==='onboard_real'&&s.motion_enabled?(document.documentElement.lang==='en'?'Live robot · ':'真机 · '):'')+(s.robot||'—')+' / '+(s.backend_label||'—')+' · '+(t.fresh&&t.valid?'状态反馈正常':'等待有效反馈');$('mode-state').textContent=(labels[s.state]||'连接未就绪')+(s.state==='active'?' · '+(s.mode_switch_pending?'切换中':s.input_mode==='pose'?'Pose':s.input_mode==='skydive'?'SkyDive':standing?'站立':'Planner'):'');
 $('connect').disabled=commandBusy||!s.setup_available;$('prepare').disabled=commandBusy||!s.prepare_available;$('start').disabled=commandBusy||!s.pose_ready;
 // Keep the selected view through startup. Motion controls have separate readiness checks.
 const showWorkspace=!!s.state&&availableTabs.length>0;
 $('workspace').hidden=!showWorkspace;
 $('waiting').hidden=showWorkspace;
 if(initialView&&showWorkspace){
   initialView=false;
   if(location.pathname==='/sim'+mobileSuffix&&!$('skydive-tab').hidden&&s.skydive){
     $('skydive-tab').click();
   }else if(s.backend==='anchor1'&&s.state==='stopped'&&availableTabs.includes('pose')){
     $('pose-tab').click();
   }else syncRoute();
 }
 $('select-planner').disabled=commandBusy||s.state!=='active'||s.mode_switch_pending||s.input_mode==='planner';$('select-pose').disabled=commandBusy||s.state!=='active'||!s.input_mode_switch_available||!s.pose_input_ready||!s.stationary||s.input_mode==='pose';$('pose-stop').disabled=s.state!=='active'||s.input_mode!=='pose';
 $('pico-state').textContent=s.pose_entry_transition?'姿态过渡中，请保持姿态':!s.pose_adapter_ready?'PICO 未启用。按安装说明配置可选接收器后使用。':s.pose_input_ready?'追踪数据就绪 · '+(s.stationary?'可切入 Pose':'先停止并等待站稳') :(s.pose_input_detail||'等待 PICO 全身数据');
 if(s.input_calibration_stage==='preset')$('pico-state').textContent='使用内置标定 · '+$('pico-state').textContent;
 if(s.input_calibration_stage==='saved')$('pico-state').textContent='已标定 · '+$('pico-state').textContent;
 if(s.input_calibration_stage==='retained')$('pico-state').textContent='标定失败，沿用上次标定 · '+$('pico-state').textContent;
 paintMessage();
 }
 async function command(action,extra={}){if(commandBusy&&action!=='estop')return;release();const revision=++commandRevision;commandBusy=true;render(state);setMessage('请求处理中…');try{const s=await post('/api/controller',{action,...extra});if(revision!==commandRevision)return;render(s);if(action==='select_wbc_version'){
 const model=(s.wbc_version||s.sonic_model),selected=model?.options?.find(item=>item.id===model.selected);
 if(model?.selected!==extra.model||!selected)throw Error('版本切换尚未确认');
 }setMessage(action==='select_wbc_version'?'版本已切换，下次准备姿态时加载':action==='estop'?'已请求终止控制器':'请求已发送，请观察状态与现场机器人')}catch(e){if(revision===commandRevision)setMessage('操作未确认：'+e.message)}finally{if(revision===commandRevision){commandBusy=false;render(state)}}}
 window.onboardMimicPlatform?.setSelectionHandler?.(async selection=>{
  if(commandBusy)throw Error('操作进行中');
  release();const revision=++commandRevision;commandBusy=true;render(state);setMessage('正在切换 WBC，请稍候');
  try{
   await post('/api/controller',{action:'select_backend',...selection});
   const deadline=Date.now()+45000;
   while(Date.now()<deadline){
    await new Promise(resolve=>setTimeout(resolve,500));
    if(revision!==commandRevision)throw Error('切换已取消');
    let next;
    try{const response=await fetch('/api/controller',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(response.ok)next=await response.json()}catch{}
    if(next?.backend_switch?.error)throw Error(next.backend_switch.error);
    if(next?.mode==='onboard_real'&&next.backend===selection.backend_id&&!next.backend_switch?.pending){render(next);setMessage(next.setup_ready?'WBC 已切换，请重新准备姿态':'WBC 已切换，请先连接服务');return}
   }
   throw Error('WBC 切换尚未确认，请检查后台状态');
  }catch(error){setMessage(error.message);throw error}
  finally{if(revision===commandRevision){commandBusy=false;render(state)}}
 });
 if($('calibration-toggle'))$('calibration-toggle').onclick=()=>{
   const body=$('calibration-body');
   body.hidden=!body.hidden;
   $('calibration-toggle').setAttribute('aria-expanded',String(!body.hidden));
 };
 if($('calibrate-input'))$('calibrate-input').onclick=()=>command('calibrate_input');
 if($('sonic-model'))$('sonic-model').onchange=()=>{
  const value=$('sonic-model').value,model=state.wbc_version||state.sonic_model;
  const selected=model?.options?.find(item=>item.id===value);
  if(commandBusy||!model?.switch_available||!selected?.installed||value===model.selected){render(state);return}
  const template='确认切换到 {robot} 的 {wbc} WBC · {version}？切换不会启动机器人。';
  const message=(window.onboardMimicI18n?.t(template)||template).replace(/\{(robot|wbc|version)\}/g,(_,key)=>({robot:state.robot||'—',wbc:state.backend_label||'—',version:selected.label}[key]));
  if(!window.confirm(message)){render(state);return}
  return command('select_wbc_version',{model:value});
 };
 $('connect').onclick=()=>command('connect_services');$('prepare').onclick=()=>command('prepare_pose',{confirm_experimental_protection:!!state.protection_executor?.configured});$('start').onclick=()=>command('start_policy',{confirm_experimental_protection:!!state.protection_executor?.configured});$('estop').onclick=()=>command('estop');$('stop').onclick=$('pose-stop').onclick=()=>{release();send(true)};
 $('select-planner').onclick=()=>command('select_input_mode',{input_mode:'planner'});$('select-pose').onclick=()=>command('select_input_mode',{input_mode:'pose'});
 for(const name of ['planner','pose','skydive'])$(name+'-tab').onclick=()=>{
   release();tab=name;
   syncRoute();
   for(const n of ['planner','pose','skydive']){
     $(n+'-tab').setAttribute('aria-selected',String(n===name));
     $(n+'-panel').hidden=n!==name;
   }
   // Keep joint warnings out of the SkyDive workspace; the camera deck needs the space.
   if(health.parentElement!==document.body)document.body.append(health);
   health.hidden=name==='skydive';
   window.skyPanel.visible();
 };
 $('speed').addEventListener('input',()=>{speedEdited=true;release()});
 $('anchor-speed')?.addEventListener('change',e=>{release();e.target.blur()});
 document.addEventListener('keydown',e=>{if(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))return;const k=e.key.toLowerCase();if(k===' '||k==='escape'){e.preventDefault();held.clear();paintHeld();send(true)}else if(keys[k]){e.preventDefault();if(!e.repeat)begin(k,keys[k])}});document.addEventListener('keyup',e=>end(e.key.toLowerCase()));
 window.addEventListener('blur',release);window.addEventListener('pagehide',release);document.addEventListener('visibilitychange',()=>{if(document.hidden)release()});
 async function poll(){const revision=commandRevision;try{const r=await fetch('/api/controller',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error();const next=await r.json();if(revision===commandRevision&&!commandBusy){pollError='';render(next)}}catch{if(revision===commandRevision&&!commandBusy){pollError='连接中断，等待恢复；不会自动启动控制器';ready=false;release();render({})}}setTimeout(poll,500)}
 setInterval(()=>{if(Date.now()-last>1500){paintHealth({});ready=false;release();dirs.forEach(b=>b.disabled=true)}send()},150);poll();
})();
