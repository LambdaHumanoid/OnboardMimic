(()=>{
 const $=id=>document.getElementById(id),held=new Map(),client=crypto.randomUUID?crypto.randomUUID():Math.random().toString(36).slice(2);
 let seq=0,token='',state={},ready=false,last=0,busy=false,commandBusy=false,speedEdited=false,tab='planner',localMessage='',messageScope='',pollError='',commandRevision=0;
 let voiceBusy=false;
 function paintVoice(){const b=$('operation-voice');if(!b)return;const enabled=state.operation_voice?.enabled;b.disabled=voiceBusy||typeof enabled!=='boolean';b.checked=enabled===true;}
 if($('operation-voice'))$('operation-voice').onchange=async()=>{const enabled=$('operation-voice').checked;voiceBusy=true;paintVoice();try{state.operation_voice=await post('/api/operation-voice',{enabled})}catch(e){setMessage(e.message)}finally{voiceBusy=false;paintVoice()}};
 const scope=s=>JSON.stringify([s.epoch,s.pids,s.state,s.input_mode,s.mode_switch_pending,s.setup_available,s.setup_message]);
 function setMessage(text){localMessage=text;messageScope=scope(state);paintMessage();}
 function paintMessage(){ $('message').textContent=pollError||state.setup_error||state.workflow_error||state.mode_switch_error||localMessage||state.setup_message||''; }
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
 async function post(path,data){if(!token||(path==='/api/controller'&&data.action!=='estop')){const r=await fetch('/api/session',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('无法获取会话');token=(await r.json()).token}const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Control-Token':token},body:JSON.stringify(data),signal:AbortSignal.timeout(5000)});const x=await r.json();if(!r.ok){if(r.status===403)token='';throw Error(x.error||'请求未确认')}return x}
 function paintHeld(){dirs.forEach(b=>b.classList.toggle('active',[...held.values()].some(x=>b.dataset.move?x.move===b.dataset.move:x.turn===b.dataset.turn)))}
 async function send(stop=false){const revision=commandRevision;if(!stop&&(!ready||!held.size||busy))return;const data={client,seq:++seq};if(stop)data.stop=true;else{const speed=Number($('speed').value);if(!$('speed').value||!Number.isFinite(speed)||speed<0||speed>Number($('speed').max)){release();setMessage('目标速度超出控制器范围');return}data.speed=speed;for(const v of held.values())Object.assign(data,v)}if(!stop)busy=true;try{await post('/api/control',data);if(revision!==commandRevision)return;setMessage(stop?'已请求停止运动':'Planner 控制中')}catch(e){held.clear();paintHeld();if(revision===commandRevision)setMessage(e.message)}finally{if(!stop)busy=false}}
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
 function render(s){if(messageScope!==scope(s))localMessage='';paintHealth(s);document.body.dataset.controllerState=s.state||"unavailable";window.onboardMimicPlatform.update(s);state=s;paintVoice();last=Date.now();const t=s.telemetry||{};ready=s.capabilities?.includes('planner')&&s.planner_control_allowed&&s.state==='active'&&s.input_mode==='planner'&&!s.mode_switch_pending&&t.fresh&&t.valid&&!t.faults?.length;if(!ready)release();dirs.forEach(b=>b.disabled=!ready||commandBusy);document.querySelectorAll('[data-stick]').forEach(p=>p.setAttribute('aria-disabled',String(!ready||commandBusy)));$('speed').disabled=!ready||held.size>0||commandBusy;if(Number.isFinite(s.max_speed))$('speed').max=s.max_speed;for(const mode of ['planner','pose'])$(mode+'-tab').hidden=!s.capabilities?.includes(mode);if(!speedEdited&&Number.isFinite(s.default_speed))$('speed').value=s.default_speed;
 const model=s.sonic_model;const modelSelect=$('sonic-model');
 if(modelSelect){
  const options=model?.options||[];const key=JSON.stringify(options);
  if(modelSelect.dataset.options!==key){modelSelect.replaceChildren(...options.map(item=>{const o=document.createElement('option');o.value=item.id;o.textContent=item.label+(item.installed?'':' · 未安装或未验证');o.setAttribute('data-i18n','');o.disabled=!item.installed;return o}));modelSelect.dataset.options=key}
  modelSelect.value=model?.selected||'';modelSelect.disabled=commandBusy||!model?.switch_available;
  $('sonic-model-note').textContent=!model?'等待版本状态':model.switch_available?'选择版本后，下次准备姿态时加载':'停止控制器后可切换版本';
 }
 const protection=s.protection;const protectionNode=$('wbc-protection');if(protectionNode){const states={disarmed:'未启动',starting:'等待 WBC 运行',monitoring:'监测中',latched:'异常已锁存',intentional_stop:'主动停止',estop:'急停优先'};protectionNode.textContent=protection?('WBC 保护：仅监测 · '+(states[protection.state]||protection.state)+' · '+(protection.output_monitoring==='sequence_verified'?'指令序号监测已接入':'指令超时监测未接入')+' · 自动执行未启用'+(protection.last_event?' · '+protection.last_event.reason:'')+(protection.adapter_error?' · '+protection.adapter_error:'')):'WBC 保护：运行端未提供监测状态，自动执行未启用';}
 const execution=s.protection_executor;if(execution?.configured&&protectionNode){const phases={0:'等待触发',1:'正在收身',2:'动作时序结束',3:'动作已中止'};protectionNode.textContent='WBC 保护：'+(!execution.fresh?'等待连接':execution.estopped?'已停止':execution.armed?'已布防':execution.watching?'监测中，等待控制输出':phases[execution.phase]||'未布防')+(execution.braking_joints?' · 超速关节减速中':'')+(execution.error&&execution.fresh?' · '+execution.error:'');}
 $('connection').textContent=(s.robot||'—')+' / '+(s.backend_label||'—')+' · '+(t.fresh&&t.valid?'状态反馈正常':'等待有效反馈');$('mode-state').textContent=(labels[s.state]||'连接未就绪')+(s.state==='active'?' · '+(s.mode_switch_pending?'切换中':s.input_mode==='pose'?'Pose':'Planner'):'');
 $('connect').disabled=commandBusy||!s.setup_available;$('prepare').disabled=commandBusy||!s.prepare_available;$('start').disabled=commandBusy||!s.pose_ready;
 $('workspace').hidden=s.state!=='active';$('waiting').hidden=s.state==='active';$('select-planner').disabled=commandBusy||s.state!=='active'||s.mode_switch_pending||s.input_mode==='planner';$('select-pose').disabled=commandBusy||!s.input_mode_switch_available||!s.pose_input_ready||!s.stationary||s.input_mode==='pose';$('pose-stop').disabled=s.state!=='active'||s.input_mode!=='pose';
 $('pico-state').textContent=s.pose_entry_transition?'2s 姿态过渡中，请保持姿态 / Blending to initial pose…':!s.pose_adapter_ready?'PICO 未启用。按安装说明配置可选接收器后使用。':s.pose_input_ready?'追踪数据就绪 · '+(s.stationary?'可切入 Pose':'先停止并等待站稳'):(s.pose_input_detail||'等待 PICO 全身数据');paintMessage();
 }
 async function command(action,extra={}){if(commandBusy&&action!=='estop')return;release();const revision=++commandRevision;commandBusy=true;render(state);setMessage('请求处理中…');try{const s=await post('/api/controller',{action,...extra});if(revision!==commandRevision)return;render(s);if(action==='select_sonic_model'){
 const model=s.sonic_model,selected=model?.options?.find(item=>item.id===model.selected);
 if(model?.selected!==extra.model||!selected)throw Error('版本切换尚未确认');
 const template='已切换到 {robot} 本体的 {version} 版本的 {wbc} WBC';
 const message=(window.onboardMimicI18n?.t(template)||template).replace(/\{(robot|version|wbc)\}/g,(_,key)=>({robot:s.robot||s.robot_id||'—',version:selected.label,wbc:s.backend_label||s.backend||'—'}[key]));
 window.alert(message);
 }setMessage(action==='select_sonic_model'?'版本已切换，下次准备姿态时加载':action==='estop'?'已请求终止控制器':'请求已发送，请观察状态与现场机器人')}catch(e){if(revision===commandRevision)setMessage('操作未确认：'+e.message)}finally{if(revision===commandRevision){commandBusy=false;render(state)}}}
 if($('sonic-model'))$('sonic-model').onchange=()=>command('select_sonic_model',{model:$('sonic-model').value});
 $('connect').onclick=()=>command('connect_services');$('prepare').onclick=()=>command('prepare_pose',{confirm_experimental_protection:!!state.protection_executor?.configured});$('start').onclick=()=>command('start_policy',{confirm_experimental_protection:!!state.protection_executor?.configured});$('estop').onclick=()=>command('estop');$('stop').onclick=$('pose-stop').onclick=()=>{release();send(true)};
 $('select-planner').onclick=()=>command('select_input_mode',{input_mode:'planner'});$('select-pose').onclick=()=>command('select_input_mode',{input_mode:'pose'});
 for(const name of ['planner','pose'])$(name+'-tab').onclick=()=>{release();tab=name;for(const n of ['planner','pose']){$(n+'-tab').setAttribute('aria-selected',String(n===name));$(n+'-panel').hidden=n!==name}};
 $('speed').addEventListener('input',()=>{speedEdited=true;release()});
 document.addEventListener('keydown',e=>{if(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))return;const k=e.key.toLowerCase();if(k===' '||k==='escape'){e.preventDefault();held.clear();paintHeld();send(true)}else if(keys[k]){e.preventDefault();if(!e.repeat)begin(k,keys[k])}});document.addEventListener('keyup',e=>end(e.key.toLowerCase()));
 window.addEventListener('blur',release);window.addEventListener('pagehide',release);document.addEventListener('visibilitychange',()=>{if(document.hidden)release()});
 async function poll(){const revision=commandRevision;try{const r=await fetch('/api/controller',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error();const next=await r.json();if(revision===commandRevision&&!commandBusy){pollError='';render(next)}}catch{if(revision===commandRevision&&!commandBusy){pollError='连接中断，等待恢复；不会自动启动控制器';ready=false;release();render({})}}setTimeout(poll,500)}
 setInterval(()=>{if(Date.now()-last>1500){paintHealth({});ready=false;release();dirs.forEach(b=>b.disabled=true)}send()},150);poll();
})();
