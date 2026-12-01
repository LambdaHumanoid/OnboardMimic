"""Model-only numerical and timing checks on Jetson; no robot I/O."""
import argparse
import importlib.util
import json
import shutil
from pathlib import Path

from onboardmimic.backends.sonic.runtime_assets import digest_file
from scripts.qualify_sonic_variant import qualify
from onboardmimic.backends.sonic.variants import model_artifacts
from onboardmimic.robots.unitree_g1.setup_support import require_idle, run


def validate(folder, resources, duration=120, variant_id="sonic_v1_1"):
    require_idle()
    import numpy as np
    import onnxruntime as ort
    folder,resources=Path(folder).resolve(),Path(resources).resolve()
    (folder/'qualification.json').unlink(missing_ok=True)
    for name,sha in model_artifacts(variant_id)["sha256"].items():
        if digest_file(folder/name)!=sha:raise ValueError('Official artifact mismatch: '+name)
    # Caller supplies trtexec FP32 engines built from these pinned models.
    spec=importlib.util.spec_from_file_location('sonic_benchmark',resources/'benchmark.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    rng=np.random.default_rng(20261201);results=[]
    for name in ('encoder','decoder'):
        model=module.Model(str(folder/'engines'/f'{name}_fp32.engine'))
        session=ort.InferenceSession(str(folder/f'model_{name}.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
        errors=[];passed=True
        for case in range(12):
            require_idle()
            for key in model.inputs:model.arrays[key][:]=rng.normal(0,[0.,.01,.1,1.][case%4],model.arrays[key].shape)
            if name=='encoder':
                model.arrays[model.inputs[0]].ravel()[:4]=0
                model.arrays[model.inputs[0]].ravel()[case//4]=1
            reference=session.run(model.outputs,{key:model.arrays[key].copy() for key in model.inputs})
            model.run()
            for key,expected in zip(model.outputs,reference):
                actual=model.arrays[key]
                passed=passed and bool(np.isfinite(actual).all() and np.allclose(expected,actual,atol=1e-3,rtol=1e-3))
                errors.append(float(np.max(np.abs(expected-actual))))
        results.append(dict(model=name,passed=passed,cases=12,max_abs_error=max(errors),
                            engine_sha256=digest_file(folder/'engines'/f'{name}_fp32.engine')))
    (folder/'numerical.json').write_text(json.dumps(results,indent=2))
    if not all(r['passed'] for r in results):raise RuntimeError('Numerical comparison failed')
    shutil.copyfile(resources/'baseline_q.json',folder/'baseline_q.json')
    planner=folder/'engines/planner_fp32.engine'
    if not planner.exists():shutil.copyfile(resources/'engines/planner_fp32.engine',planner)
    binary=folder/'native_benchmark'
    run(['g++','-std=c++17','-O2',str(resources/'native_benchmark.cpp'),
                    '-I/usr/local/cuda/include','-L/usr/local/cuda/lib64',
                    '-Wl,-rpath,/usr/local/cuda/lib64','-lnvinfer','-lcudart','-pthread','-o',str(binary)])
    with (folder/'native-benchmark.json').open('w') as output:
        run([str(binary),str(duration)],cwd=folder,stdout=output)
    require_idle()
    return qualify(folder, variant_id)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--resources',type=Path,required=True)
    parser.add_argument("--model", choices=("sonic_v1_1", "low_latency"), default="sonic_v1_1")
    args=parser.parse_args()
    print(json.dumps(validate(args.folder,args.resources,variant_id=args.model),indent=2))
