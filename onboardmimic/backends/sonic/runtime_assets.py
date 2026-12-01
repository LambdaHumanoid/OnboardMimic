"""Validate native SONIC cache headers before launching any controller process."""
import ctypes
import hashlib
from pathlib import Path

CACHES=(('policy/release/model_decoder.onnx','policy/release/policy_model_decoder.trt'),
        ('policy/release/model_encoder.onnx','policy/release/encoder_model_encoder.trt'),
        ('planner/target_vel/V2/planner_orin_compatible.onnx','planner/target_vel/V2/planner_planner_orin_compatible.trt'))

def digest_file(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def gpu_name():
    cuda=ctypes.CDLL('libcuda.so.1')
    if cuda.cuInit(0)!=0:raise RuntimeError('CUDA 初始化失败，未启动控制器')
    buf=ctypes.create_string_buffer(256)
    if cuda.cuDeviceGetName(buf,256,0)!=0:raise RuntimeError('无法核对 GPU，未启动控制器')
    return buf.value.decode()


def verify_gain_support(command):
    """Probe before hardware arguments: old binaries must not ignore new gains."""
    import subprocess
    if '--motor-gains-json' not in command:
        return
    result = subprocess.run([command[0], '--gain-profile-version'], capture_output=True,
                            text=True, timeout=5)
    if result.returncode or result.stdout.strip() != 'OM_SONIC_GAIN_PROFILE_V1':
        raise RuntimeError('SONIC binary lacks gain profile support; rebuild before starting')

def validate_caches(deploy, gpu=None, model='release'):
    if __package__:
        from .variants import variant, installed
    else:
        from variants import variant, installed
    deploy=Path(deploy)
    policy=variant(model)['directory']
    caches=tuple((a.replace('policy/release',policy),b.replace('policy/release',policy)) for a,b in CACHES)
    if model != 'release':
        import json
        if not installed(deploy,model):raise RuntimeError('SONIC model is not installed or validated')
        report=json.loads((deploy/policy/'qualification.json').read_text())
        for name in ('model_encoder.onnx','model_decoder.onnx','observation_config.yaml',
                     'encoder_model_encoder.trt','policy_model_decoder.trt'):
            if report.get('sha256',{}).get(name)!=digest_file(deploy/policy/name):
                raise RuntimeError('SONIC model qualification does not match installed files')
    for onnx,cache in caches:
        for name in (onnx,cache):
            if not (deploy/name).is_file():raise RuntimeError('缺少推理模型或缓存：'+name+'；未启动控制器，请修复发布制品')
        if (deploy/cache).stat().st_size<=64:raise RuntimeError('推理缓存为空或截断：'+cache)
    gpu=gpu if gpu is not None else gpu_name()
    for onnx,cache in caches:
        digest=digest_file(deploy/onnx)
        digest=hashlib.sha256((digest+gpu).encode()).hexdigest()
        expected=hashlib.sha256((digest+'0').encode()).hexdigest().encode()
        with (deploy/cache).open('rb') as stream:actual=stream.read(64)
        if actual!=expected:raise RuntimeError('推理缓存与模型、GPU 或精度不匹配：'+cache+'；未启动控制器')
    return {'validated':True,'gpu':gpu,'cache_count':len(caches),'model':model}

if __name__=='__main__':
    import sys,os,json
    model='release'; command=sys.argv[2:]
    if command[:1]==['--model']:
        model=command[1];command=command[2:]
    verify_gain_support(command)
    result=validate_caches(sys.argv[1],model=model)
    print('Runtime assets verified: '+json.dumps(result),flush=True)
    if command:os.execv(command[0],command)
