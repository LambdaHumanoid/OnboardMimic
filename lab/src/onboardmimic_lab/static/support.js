// Public HTTP capability metadata; Lab never imports OM backend implementations.
window.labSupport = {
 runtime: null,
 unsupported(runtime) {
  const lab=(runtime===undefined?this.runtime:runtime)?.lab;
  return lab?.recording_supported===false && lab?.replay_supported===false;
 },
 message(runtime) {
  const s=runtime===undefined?this.runtime:runtime;
  if(!this.unsupported(s))return '';
  const t=window.labLanguage.text,lab=s.lab;
  const names=(lab.supported_wbcs||[]).map(w=>(w.label||w.id)+(w.versions?.length?' ('+w.versions.map(v=>v.label||v.id).join(' / ')+')':'')).join('、');
  return (lab.backend_label||s.backend||'WBC')+
   t(' 目前不支持数采与回放',' does not currently support recording or replay')+'\n'+
   t('目前支持的 WBC 和版本：','Currently supported WBCs and versions: ')+
   (names||t('暂无','None'));
 }
};
