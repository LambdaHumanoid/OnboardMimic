"""Build and qualify isolated SONIC variants on an idle Jetson, without robot I/O."""
import os
from pathlib import Path
import shutil

from onboardmimic.core.paths import ROOT
from onboardmimic.backends.sonic.runtime_assets import digest_file
from onboardmimic.backends.sonic.variants import model_artifacts, variant
from onboardmimic.robots.unitree_g1.setup_support import require_idle, run
from scripts.validate_sonic_variant import validate

EXTRA_VARIANTS = ('sonic_v1_1', 'low_latency')


def verified_sources(policy_root):
    """Return only pinned source assets; never import another target's caches."""
    result = []
    for model in EXTRA_VARIANTS:
        for name, expected in model_artifacts(model)['sha256'].items():
            path = Path(policy_root)/model/name
            if not path.is_file() or digest_file(path) != expected:
                raise ValueError('SONIC model artifact missing or corrupt: '+str(path))
            result.append((model, name, path))
    return result


def fetch_sources(folder, model):
    recipe = model_artifacts(model)
    for name, expected in recipe['sha256'].items():
        dest = folder/name
        if dest.exists():
            if digest_file(dest) != expected:
                raise ValueError('SONIC model artifact mismatch: '+str(dest))
            continue
        from huggingface_hub import hf_hub_download
        source = Path(hf_hub_download(repo_id='nvidia/GEAR-SONIC',
                      filename=model+'/'+name, revision=recipe['revision']))
        if digest_file(source) != expected:
            raise ValueError('SONIC downloaded artifact mismatch: '+name)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = dest.with_suffix(dest.suffix+'.partial')
        try:
            shutil.copyfile(source, temporary)
            temporary.replace(dest)
        finally:
            temporary.unlink(missing_ok=True)


def build_flags(major):
    if major == 8:
        return ['--workspace=2048', '--buildOnly', '--noTF32']
    if major == 10:
        return ['--memPoolSize=workspace:2048', '--skipInference', '--noTF32']
    raise ValueError('Unsupported TensorRT major: '+str(major))


def install(deploy=None):
    require_idle()
    import tensorrt
    deploy = Path(deploy) if deploy else ROOT/'onboardmimic/backends/sonic/deploy'
    flags = build_flags(int(tensorrt.__version__.split('.')[0]))
    trtexec = os.environ.get('TRTEXEC', '/usr/src/tensorrt/bin/trtexec')
    for model in EXTRA_VARIANTS:
        require_idle()
        folder = deploy/variant(model)['directory']
        # Invalidate previous approval before changing any model or engine.
        (folder/'qualification.json').unlink(missing_ok=True)
        fetch_sources(folder, model)
        (folder/'engines').mkdir(exist_ok=True)
        (folder/'logs').mkdir(exist_ok=True)
        for kind in ('encoder', 'decoder'):
            require_idle()
            engine = folder/'engines'/(kind+'_fp32.engine')
            engine.unlink(missing_ok=True)
            with (folder/'logs'/(kind+'-build.log')).open('w') as log:
                run([trtexec, '--onnx='+str(folder/('model_'+kind+'.onnx')),
                     '--saveEngine='+str(engine), *flags], stdout=log, stderr=log)
        # Refresh the shared planner input for each target validation run.
        shutil.copyfile(deploy/'onboard/engines/planner_fp32.engine', folder/'engines/planner_fp32.engine')
        validate(folder, deploy/'onboard', variant_id=model)
        print('SONIC variant validated / SONIC 版本验证通过: '+model, flush=True)


if __name__ == '__main__':
    install()
