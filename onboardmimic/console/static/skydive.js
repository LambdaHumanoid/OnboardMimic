(() => {
  const panel = document.getElementById('skydive-panel');
  const get = id => document.getElementById('sky-'+id);
  let lang, state={}, switching, change, post, pending=false, error='', sent='';
  let press=null, suppress=null;
  const t = (zh,en) => lang.startsWith('en') ? en : zh;
  const realRobot = () => state.mode==='onboard_real' && state.motion_enabled===true;
  const configQuery = new URL(document.currentScript.src).search;
  let display, displayRequest;
  function renderGuide() {
    const guide=get('guide');
    if(!guide)return;
    guide.replaceChildren();
    const add=(parent,tag,text,cls='')=>{
      const node=document.createElement(tag);
      node.className=cls;
      node.textContent=text;
      parent.append(node);
      return node;
    };
    const guideData=display?.guide;
    const task=guideData?.[lang]??guideData?.['zh-CN']??guideData?.en;
    const title=display?.example?t('示例任务','Example task'):t('任务目标','Task objective');
    add(guide,'div',t('机器人控制','Robot control')+' · '+title,'sky-guide-title');
    add(guide,'h3',task?.goal??(display?t('任务指引不可用','Guide unavailable'):t('正在加载…','Loading…'))).id='sky-goal';
    if(!task)return;
    if(task.steps.length){
      const list=add(guide,'ol','');
      for(const step of task.steps)add(list,'li',step);
    }
    function tip(label,text,cls='sky-tip'){
      const p=add(guide,'p','',cls);
      add(p,'b',label);
      p.append(' '+text);
    }
    if(task.important)tip(t('注意','Important'),task.important,'sky-tip sky-tip-grasp');
    for(const text of task.tips)tip(t('提示','Tip'),text);
  }
  function renderDisplay(){
    renderGuide();
    for(const group of groups)for(const id of group.streams){
      const canvas=get(id);
      if(canvas)canvas.parentElement.querySelector('span').textContent=
        !display?t('正在加载…','Loading…'):display.cameras.includes(id)?
        t('等待实时画面','Waiting for live video'):t('占位 · 未接入相机','Mock · No camera');
    }
  }
  async function loadDisplay(){
    try{
      const response=await fetch('/api/skydive-config'+configQuery,{cache:'no-store',signal:AbortSignal.timeout(4000)});
      if(!response.ok)throw Error();
      display=await response.json();
      if(!Array.isArray(display?.cameras))throw Error();
    }catch{display={cameras:[]}}
    renderDisplay();
    cameras();
  }
  function showGuide(open) {
    const guide=get('guide'), button=get('guide-toggle');
    if(!guide)return;
    guide.hidden=!open;
    button.setAttribute('aria-expanded',String(open));
    button.textContent=open?t('收起指引','Hide guide'):t('任务指引','Task guide');
    if(open)guide.scrollTop=0;
  }
  // This is a local view preference. It never selects an input mode or sends a command.
  const fits = matchMedia('(min-width: 760px) and (min-height: 500px)');
  let pinView = true;
  function syncView() {
    const pin=get('pin');
    const available=!!pin && !panel.hidden && fits.matches && !!state.skydive &&
      (state.state==='active' || state.state==='stopped');
    const locked=available && pinView;
    const root=document.documentElement;
    if(root.classList.contains('sky-locked')!==locked){
      root.classList.toggle('sky-locked',locked);
      window.scrollTo(0,0);
    }
    if(pin){
      pin.hidden=!available;
      pin.setAttribute('aria-pressed',String(locked));
      pin.textContent=locked?t('解锁页面','Unlock page'):t('锁定页面','Lock page');
    }
  }
  fits.addEventListener('change',syncView);
  const buttons = items => items.map(([id,zh,en]) =>
    `<button type="button" disabled data-action="${id}">${t(zh,en)}</button>`).join('');
  const card = (title,items,foot='') => `<div class="sky-card"><h3>${title}${foot}</h3><div class="sky-grid">${buttons(items)}</div></div>`;
  function arm(side) {
    const items = [['forward','前伸','Forward'],['backward','后收','Back'],['left','向左','Left'],
      ['right','向右','Right'],['up','抬高','Up'],['down','降低','Down'],['roll_in','内旋','Roll in'],['roll_out','外旋','Roll out'],
      ['open','张开','Open'],['grasp','握合','Grasp']];
    return card(side==='left'?t('左臂','Left arm'):t('右臂','Right arm'),
      items.map(([id,...labels])=>[side+'_'+id,...labels]),`<small id="sky-${side}"></small>`);
  }
  function build() {
    releaseStride();
    lang=document.documentElement.lang;
    const camera=(key,title)=>
      `<figure><canvas hidden id="sky-${key}" role="img" aria-label="${title}"></canvas><figcaption>${title}</figcaption><span></span></figure>`;
    const guideButton=realRobot()?'<button id="sky-guide-toggle" type="button" aria-controls="sky-guide"></button>':'';
    panel.innerHTML=`<div class="sky-line sky-tools"><strong id="sky-message" role="status"></strong><button id="sky-pin" type="button" hidden></button>${guideButton}<button id="sky-toggle" disabled></button></div>
      <div class="sky-cameras">${['head','depth','left_wrist','left_wrist_depth'].map(
        (id,i)=>camera(id,t('相机视角 ','Camera view ')+(i+1))).join('')}</div>
      <div class="sky-line sky-steps"><b>${t('动作幅度','Step size')}</b>${buttons([['step_medium','适中幅度','Medium'],['step_large','较大幅度','Large']])}<small id="sky-size"></small></div>
      <div class="sky-deck">
      ${realRobot()?'<aside id="sky-guide" hidden tabindex="0" aria-labelledby="sky-goal"></aside>':''}
      ${card(t('移动与转向','Locomotion'),[['walk_forward','↑ 前进','↑ Forward'],['walk_backward','↓ 后退','↓ Back'],['walk_left','← 左移','← Left'],['walk_right','→ 右移','→ Right'],['turn_left','↶ 左转','↶ Turn L'],['turn_right','↷ 右转','↷ Turn R'],['home','上身复位','Upper reset']])}
      ${card(t('躯干','Torso'),[['waist_forward','前倾','Lean'],['waist_backward','后仰','Lean back'],['waist_left','左转','Turn L'],['waist_right','右转','Turn R'],['waist_roll_left','左倾','Tilt L'],['waist_roll_right','右倾','Tilt R'],['waist_up','起身','Rise'],['waist_down','下蹲','Lower'],['waist_reset','躯干复位','Reset torso']])}
      ${arm('left')}${arm('right')}</div>`;
    renderDisplay();
    displayRequest??=loadDisplay();
    showGuide(false);
    syncView();
  }
  function paint() {
    if(!state.skydive || panel.hidden) return;
    if(lang!==document.documentElement.lang || !!get('guide')!==realRobot()) build();
    const data=state.skydive, active=state.input_mode==='skydive';
    const blocked=switching||state.state!=='active'||state.mode_switch_pending;
    const canEnter=!blocked&&state.stationary&&state.input_mode==='planner'&&state.input_mode_switch_available;
    get('toggle').textContent=active?t('返回站立','Stand'):t('进入 SkyDive','Enter SkyDive');
    get('toggle').disabled=active?blocked:!canEnter;
    const busy=pending||sent===data.revision||!data.ready;
    const status=get('message');
    const adjusted=data.motion?.wrist_adjustment_m?.some(distance=>distance>.01);
    status.classList.toggle('warning',!!(error||data.action_error));
    status.textContent=error||(data.action_error?t('手部指令未确认，请检查连接','Hand command unconfirmed. Check connection.'):
      !active?(canEnter?t('站立就绪','Standing ready'):t('请先启动 Anchor 1 并站稳','Start Anchor 1 and stand still')):
      press?.started?t('连续迈步 · 松开收脚','Walking · Release to finish'):
      busy&&data.action?.startsWith('stride_')?t('收脚中…','Finishing step…'):
      busy?t('等待执行反馈…','Waiting for feedback…'):
      adjusted?t('可操作 · 手腕目标已按臂展调整','Ready · Wrist target adjusted for reach'):
      t('点按一步 · 前后长按最多三步','Tap for 1 step · Hold ↑/↓ for up to 3'));
    for(const b of panel.querySelectorAll('[data-action]')) {
      const id=b.dataset.action;
      b.disabled=!!(blocked||!active||(busy&&b!==press?.button)||!data.actions.includes(id));
      b.classList.toggle('sky-held',b===press?.button&&press.started);
      if(id.startsWith('step_')) b.setAttribute('aria-pressed',String(id==='step_'+data.profile));
    }
    const [label,arm,step,angle]={
      fine:[t('小','Fine'),2,4,6], medium:[t('适中幅度','Medium'),4,8,12], large:[t('较大幅度','Large'),7,10,18]
    }[data.profile];
    get('size').textContent=t('当前：','Current: ')+label+' · '+t('手臂 ','Arm ')+arm+'\u00a0cm · '+t('步长 ','Step ')+step+'\u00a0cm · '+t('转向 ','Turn ')+angle+'°';
    for(const side of ['left','right']){
      const h=data.hands?.[side];
      get(side).textContent=t('末端 · ','End effector · ')+(h?.error?t('连接异常','Fault'):h?.ready?t('已连接','Connected'):h?t('等待反馈','Waiting'):t('未接入','Not connected'));
    }
  }
  function releaseStride() {
    const p=press;
    if(!p)return;
    press=null;
    clearTimeout(p.timer);
    if(!p.started)return;
    if(p.revision)post('/api/action',{action:'stride_end',revision:p.revision}).catch(()=>{});
    paint();
  }
  function holding(p){
    return press===p&&!panel.hidden&&!document.hidden&&!switching&&state.state==='active'&&
      state.input_mode==='skydive'&&!state.mode_switch_pending&&!!state.skydive;
  }
  async function advance(p,action,revision){
    if(!holding(p))return releaseStride();
    const first=!p.started;
    if(first){
      if(!state.skydive.ready||state.skydive.revision!==revision||pending)return releaseStride();
      p.started=true;pending=true;error='';suppress=p.button;paint();
    }
    const began=performance.now();
    try{
      const result=await post('/api/action',{action,revision},
        ()=>holding(p)&&performance.now()-began<150);
      if(first){sent=revision;p.revision=result.revision}
      if(press!==p){
        if(first&&p.revision)post('/api/action',{action:'stride_end',revision:p.revision}).catch(()=>{});
        return;
      }
      if(!result.hold_revision||result.revision!==p.revision||!holding(p))return releaseStride();
      p.timer=setTimeout(()=>advance(p,'stride_hold',result.hold_revision),70);
    }catch(ex){
      if(press===p){
        error=first?t('连步未确认，请核对状态','Stride unconfirmed. Check state'):
          t('连步已结束，请等待站稳','Stride ended. Wait until steady');
        releaseStride();
      }
    }finally{if(first)pending=false;paint()}
  }
  panel.addEventListener('pointerdown',e=>{
    const b=e.target.closest('[data-action]');
    if(!e.isPrimary||e.button!==0||!b||b.disabled||press)return;
    suppress=null;
    const action={walk_forward:'stride_forward',walk_backward:'stride_backward'}[b.dataset.action];
    const s=state.skydive;
    if(!action||pending||!s?.ready||!s.actions.includes(action))return;
    b.setPointerCapture(e.pointerId);
    const p=press={button:b,id:e.pointerId,started:false};
    p.timer=setTimeout(()=>advance(p,action,s.revision),350);
  });
  for(const name of ['pointerup','pointercancel','lostpointercapture']){
    window.addEventListener(name,e=>{if(press?.id===e.pointerId)releaseStride()},true);
  }
  panel.addEventListener('pointermove',e=>{
    if(press?.id!==e.pointerId)return;
    const r=press.button.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom){
      suppress=press.button;releaseStride();
    }
  });
  window.addEventListener('blur',releaseStride);
  window.addEventListener('pagehide',releaseStride);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)releaseStride()});
  panel.addEventListener('keydown',e=>{
    if(e.key==='Escape' && get('guide')?.hidden===false){
      e.stopPropagation();
      showGuide(false);
      get('guide-toggle').focus();
    }
    if(e.key===' ' && (e.target===get('guide-toggle') || e.target===get('guide')))e.stopPropagation();
  });
  panel.onclick=async e=>{
    const b=e.target.closest('button');
    if(b===suppress&&e.detail){suppress=null;return}
    if(!b||b.disabled)return;
    if(b===get('guide-toggle')){
      if(!press)showGuide(get('guide').hidden);
      return;
    }
    if(b===get('pin')){pinView=!pinView;syncView();return}
    error='';
    if(b===get('toggle')){
      releaseStride();
      return change('select_input_mode',{input_mode:state.input_mode==='skydive'?'planner':'skydive'});
    }
    if(press||!b.dataset.action)return;
    if(pending||!state.skydive?.ready)return;
    pending=true;
    const revision=state.skydive.revision;
    paint();
    try {
      await post('/api/action',{action:b.dataset.action,revision});
      sent=revision;
    } catch(ex){error=t('操作未确认，请核对状态','Unconfirmed. Check current state')+' · '+(window.onboardMimicI18n?.t(ex.message)||ex.message)}
    finally {pending=false;paint()}
  };
  let cameraToken;
  const groups=[{streams:['head','depth']},{streams:['left_wrist','left_wrist_depth']}];
  async function sessionToken(){
    const session=await fetch('/api/session',{cache:'no-store',signal:AbortSignal.timeout(1500)});
    if(!session.ok)throw Error('Session unavailable');
    return (await session.json()).token;
  }
  async function readFrame(id,token) {
    const response=await fetch('/api/camera/'+id+'.jpg',{
      headers:{'X-Control-Token':token},cache:'no-store',signal:AbortSignal.timeout(1000)
    });
    if(response.status===403)cameraToken=null;
    if(!response.ok)throw Error('No frame');
    const blob=await response.blob();
    const header=new Uint8Array(await blob.slice(0,18).arrayBuffer());
    // Pair IDs belong to a single camera. External producers may omit them.
    const pair=header.length===18 && header[2]===255 && header[3]===254 && header[4]===0 && header[5]===14 &&
      String.fromCharCode(...header.slice(6,10))==='OMP1' ? header.slice(10,18).join('.') : null;
    return {pair,blob};
  }
  function hideFrames(group){
    group.lastFrame=0;
    for(const id of group.streams)if(get(id))get(id).hidden=true;
  }
  function draw(id,bitmap){
    const canvas=get(id);
    if(canvas.width!==bitmap.width)canvas.width=bitmap.width;
    if(canvas.height!==bitmap.height)canvas.height=bitmap.height;
    canvas.getContext('2d',{alpha:false}).drawImage(bitmap,0,0);
    canvas.hidden=false;
  }
  function cameras(){
    if(!panel.getClientRects().length||document.hidden||!get('head'))return;
    for(const group of groups)if(!group.busy && display?.cameras.includes(group.streams[0]))refresh(group);
  }
  async function refresh(group){
    group.busy=true;
    const {streams}=group;
    let delay=500;
    try {
      const token=await (cameraToken??=sessionToken());
      const frames=await Promise.all(streams.map(id=>readFrame(id,token).catch(()=>null)));
      if(frames.some(f=>f?.pair) && frames[0]?.pair!==frames[1]?.pair){
        delay=frames.every(Boolean)?35:500;
        return;
      }
      const images=await Promise.all(frames.map(f=>f?createImageBitmap(f.blob).catch(()=>null):null));
      try {
        if(!images.some(Boolean) || (frames[0]?.pair && !images.every(Boolean)))return;
        if(panel.hidden||document.hidden)return;
        // One browser paint for both views. Never clear a visible image while decoding.
        images.forEach((image,i)=>{
          if(image)draw(streams[i],image);
          else get(streams[i]).hidden=true;
        });
        group.lastFrame=performance.now();
        delay=85;
      } finally {images.forEach(image=>image?.close())}
    }catch{cameraToken=null}
    finally{setTimeout(()=>{group.busy=false;cameras()},delay)}
  }
  setInterval(()=>{
    for(const group of groups)if(group.lastFrame && performance.now()-group.lastFrame>1000)hideFrames(group);
  },200);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)groups.forEach(hideFrames);else cameras()});
  window.skyPanel={
    visible(){
      if(panel.hidden){releaseStride();showGuide(false)}
      groups.forEach(hideFrames);
      paint();syncView();cameras();
    },
    update(s,busy,command,send){
      if(state.input_mode!==s.input_mode)error='';
      const refreshView=state.state!==s.state || !!state.skydive!==!!s.skydive;
      state=s;switching=busy;change=command;post=send;
      if(press&&!holding(press))releaseStride();
      if(refreshView)syncView();
      paint();cameras();
    }
  };
})();
