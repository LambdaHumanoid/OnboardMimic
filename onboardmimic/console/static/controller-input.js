(()=>{'use strict';
 const select=document.getElementById('pose-input-device'),status=document.getElementById('pose-controller-status');
 if(!select)return;
 let busy=false,generation=0,last=null,error='';
 const t=(zh,en)=>document.documentElement.lang==='en'?en:zh;
 function render(){
   const anchor=help?.hidden===false;
   select.setAttribute('aria-label',t('手柄模式','Controller mode'));
   select.disabled=busy||!last?.configured;
   if(!busy)select.checked=!!last?.enabled;
   if(anchor){
     status.textContent=error||(!last?.configured?t('等待 Lab 手柄服务','Waiting for Lab controller service'):'');
     if(error||!last?.configured)return;
   }
   if(error){status.textContent=error;return;}
   if(!last){status.textContent=t('正在连接手柄服务','Connecting controller service');return;}
   const messages={release_buttons:t('请先松开 A/X','Release A/X first'),pose:t('已请求进入 Pose','Pose requested'),planner:t('已请求返回 Planner','Planner requested'),recording:t('已请求开始数采','Recording requested'),stopping:t('正在结束数采','Finishing recording'),saving:t('正在保存','Saving')};
   const raw=last.error||'';
   const parts=raw.split(' / ');
   const detail=raw?(t(parts[0],parts[1]||parts[0])):(messages[last.result]||'');
   if(anchor){status.textContent=detail;return;}
   status.textContent=busy?t('正在切换操作方式','Changing input device'):!last.enabled?t('手柄快捷键已关闭','Controller shortcuts off'):[t('左','L')+': '+(last.fresh?.left?'✓':'—'),t('右','R')+': '+(last.fresh?.right?'✓':'—'),detail].filter(Boolean).join(' · ');
 }
 async function json(url,options={}){const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(6000),...options});const body=await response.json();if(!response.ok)throw Error(body.error||t('手柄服务不可用','Controller service unavailable'));return body;}
 select.onchange=async()=>{
   const enabled=select.checked;busy=true;generation++;error='';render();
   try{const session=await json('/api/session');last=await json('/api/controller-input',{method:'POST',headers:{'Content-Type':'application/json','X-Control-Token':session.token},body:JSON.stringify({enabled})});}
   catch(e){error=e.message;}finally{busy=false;render();}
 };
 async function poll(){const current=generation;try{const next=await json('/api/controller-input');if(!busy&&current===generation){last=next;error='';render();}}catch(e){if(!busy){error=t('手柄服务连接中断','Controller service disconnected');last=null;render();}}setTimeout(poll,1500);}
 const help=document.getElementById('shortcut-help');
 if(help)new MutationObserver(render).observe(help,{attributes:true,attributeFilter:['hidden']});
 new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
 render();poll();
})();
