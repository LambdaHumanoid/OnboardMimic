"""Development-only ONNX conversion comparison on CPU; no robot I/O."""
import gc
import hashlib
import json
import time
from pathlib import Path
import numpy as np
import onnxruntime as ort


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1048576),b''):h.update(chunk)
    return h.hexdigest()


options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
base=Path('../planner/target_vel/V2');results=[];references=[];feeds=[];cases=[]
names=('planner_sonic.onnx','planner_orin_compatible.onnx')
for model_index,name in enumerate(names):
    session=ort.InferenceSession(str(base/name),sess_options=options,providers=['CPUExecutionProvider'])
    if model_index==0:
        for mode in (0,1,4):
            for seed in (0,42,1234,65535):
                for perturb in (False,True):
                    feed={}
                    for v in session.get_inputs():
                        dtype={'tensor(float)':np.float32,'tensor(int64)':np.int64,'tensor(int32)':np.int32,'tensor(bool)':np.bool_}[v.type]
                        shape=[x if isinstance(x,int) else 1 for x in v.shape];a=np.zeros(shape,dtype=dtype)
                        if v.name=='context_mujoco_qpos':
                            a.reshape(-1,36)[:,2]=.78874;a.reshape(-1,36)[:,3]=1;a.reshape(-1,36)[:,7:]=json.loads(Path('baseline_q.json').read_text())
                            if perturb:a.reshape(-1,36)[:,7:]+=np.random.default_rng(seed).uniform(-.01,.01,(4,29)).astype('float32')
                        elif v.name=='mode':a.fill(mode)
                        elif v.name in ('facing_direction','movement_direction'):
                            a.flat[0]=1
                            if perturb and v.name=='facing_direction':a[:]=[np.cos(.3),np.sin(.3),0]
                        elif v.name=='target_vel':a.fill(.3 if mode==1 else 0)
                        elif v.name in ('height','target_height'):a.fill(.75 if mode==4 else -1)
                        elif v.name=='random_seed':a.fill(seed)
                        elif v.name=='allowed_pred_num_tokens':a.flat[3:6]=1
                        feed[v.name]=a
                    feeds.append(feed);cases.append(dict(mode=mode,seed=seed,perturbed_context=perturb))
    for i,feed in enumerate(feeds):
        before=time.monotonic();out=session.run(None,feed);elapsed=time.monotonic()-before
        assert all(np.isfinite(a).all() for a in out)
        if model_index==0:references.append(out)
        else:
            errors=[float(np.max(np.abs(a-b))) for a,b in zip(out,references[i])]
            for a,b in zip(out,references[i]):np.testing.assert_allclose(a,b,atol=5e-4,rtol=5e-4)
            results.append(dict(cases[i],max_abs_errors=errors,cpu_inference_seconds=elapsed,passed=True))
        print(name,i,'seconds',elapsed,flush=True)
    del session;gc.collect()
report=dict(schema=1,passed=True,models={n:digest(base/n) for n in names},cases=results,
            scope='CPU ONNX original vs compatible across modes, seeds and posture perturbations; no motor output')
Path('planner_validation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)
