const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
let english=false;
const context={window:{labLanguage:{text:(zh,en)=>english?en:zh}}};
vm.runInNewContext(fs.readFileSync('lab/src/onboardmimic_lab/static/support.js','utf8'),context);
const support=context.window.labSupport;
for(const name of ['Anchor 1']){
 support.runtime={backend:name,lab:{backend_label:name,recording_supported:false,replay_supported:false,supported_wbcs:[{id:'sonic',label:'SONIC',versions:[{id:'release',label:'v1.0'},{id:'sonic_v1_1',label:'v1.1'},{id:'low_latency',label:'low latency'}]}]}};
 english=false;
 assert.match(support.message(),/不支持数采与回放\n目前支持的 WBC 和版本：/);assert.match(support.message(),/SONIC/);assert.match(support.message(),/v1.0 \/ v1.1 \/ low latency/);
 english=true;assert.match(support.message(),/does not currently support recording or replay/);
 support.runtime={lab:{recording_supported:true,replay_supported:true,record_ready:false}};
 assert.equal(support.unsupported(),false);assert.equal(support.message(),'');
}
support.runtime=null;assert.equal(support.message(),'');
console.log('Lab WBC support, language switch and return to supported WBC: PASS');
