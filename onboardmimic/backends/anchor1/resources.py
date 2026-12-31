"""Anchor identity and assets, independent of SONIC installations."""
import hashlib
from functools import lru_cache
import json
import os
import platform
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LEGACY_REVISION = '17790b33a299c932f4570bb9197f6e0b38081b66'
REVISION = '329544575d65952e9825adc61dbc24b330531ed2'
REST_JOINTS = 'deploy/utils/teleop/presets/smpl_rest_joints_24.npz'
MODEL = 'anchor_1_release_v0'
PLANNER_BINARY = 'deploy/target/release/om_motionbricks'
TRT_PLANNER = PLANNER_BINARY+'_trt'
TRT_POLICY = 'deploy/target/release/om_anchor_policy_trt'
PLANNER_DIR = 'artifacts/planner/motionbricks/'
PLANNER_MODEL = PLANNER_DIR+'mmm_v6_g1_fp32_trt103.onnx'
PLANNER_FILES = tuple(PLANNER_MODEL+s for s in ('','.locomotion.json','.targets.npy','.tuning.json')) + (
    PLANNER_DIR+'NOTICE.txt', PLANNER_DIR+'NVIDIA-Open-Model-Agreement.txt')


def engine_files(binary, planner):
    if planner == TRT_POLICY and binary != TRT_POLICY:
        raise ValueError('Shared MotionBricks requires the TensorRT policy')
    names = []
    if binary == TRT_POLICY:
        names.extend(('encoder.engine','decoder.engine'))
    if planner in (TRT_PLANNER, TRT_POLICY):
        names.extend(('planner.engine','compare_motionbricks'))
    return ['deploy/target/release/'+name for name in names]


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()
MEASURED_SPEED_LIMIT_RAD_S = 15.0


def runtime_library():
    suffix = {'x86_64':'x64', 'aarch64':'aarch64'}[platform.machine()]
    return 'deploy/thirdparty/onnxruntime-linux-'+suffix+'-1.16.3/lib/libonnxruntime.so.1.16.3'


def parameters():
    return json.loads((ROOT/'parameters.json').read_text())


def config():
    path = os.environ.get('OM_ANCHOR_CONFIG')
    if not path:
        raise ValueError('Anchor 1 installation not configured: OM_ANCHOR_CONFIG')
    value = json.loads(Path(path).read_text())
    if value.get('schema') != 1 or value.get('revision') not in (REVISION, LEGACY_REVISION):
        raise ValueError('Anchor 1 installation revision mismatch')
    if value.get('binary') != TRT_POLICY and Path(value.get('binary','')).name not in ('anchor_offline_policy','anchor_offline_policy_trt'):
        raise ValueError('Anchor executable must be the inference-only adapter')
    return value


@lru_cache(maxsize=4)
def _planner_metadata(path, inode, modified):
    # Catalog queries construct adapters frequently. Only cache capability
    # display, never the validation result used for admission or launch.
    return json.loads(path.read_text()).get('planner') in (PLANNER_BINARY,TRT_PLANNER,TRT_POLICY)


def planner_available():
    location = os.environ.get('OM_ANCHOR_CONFIG')
    if not location:
        return False
    try:
        path = Path(location)
        info = path.stat()
        return _planner_metadata(path, info.st_ino, info.st_mtime_ns)
    except (OSError, ValueError, AttributeError):
        return False


def validate(value=None):
    if value is None:
        value = config()
    root = Path(value['root']).resolve()
    manifest = json.loads((root/'policy'/MODEL/'model_manifest.json').read_text())
    if (manifest['model'] != MODEL or manifest['deployment_contract'] != 'anchor_feedback_v1'
            or manifest['encoder']['input_dim'] != 327 or manifest['decoder']['input_dim'] != 1319):
        raise ValueError('Anchor model contract mismatch')
    hashes = value.get('files', {})
    required = {'policy/'+MODEL+'/'+name for name in manifest['files']}
    required.update(('deploy/offline/offline_policy.cpp',
        'deploy/src/g1/g1_deploy_onnx_ref/include/policy_parameters.hpp'))
    if value.get('revision') == REVISION:
        required.update((REST_JOINTS,'policy/'+MODEL+'/model_manifest.json'))
        if Path(value['binary']).name == 'anchor_offline_policy':
            required.add(runtime_library())
    engines = engine_files(value['binary'], value.get('planner'))
    if engines:
        if value['revision'] != REVISION:
            raise ValueError('TensorRT requires the pinned Anchor revision')
        required.update(engines)
        required.add(runtime_library())
        for name in engines+[value['binary'],value.get('planner')]:
            if name and (root/name).resolve() != root/name:
                raise ValueError('Unexpected TensorRT resource path')
    if value.get('planner'):
        if value['revision'] != REVISION or value['planner'] not in (PLANNER_BINARY,TRT_PLANNER,TRT_POLICY):
            raise ValueError('Unsupported Anchor planner')
        required.update((*PLANNER_FILES, value['planner'], runtime_library()))
    if not required.issubset(hashes):
        raise ValueError('Incomplete Anchor installation manifest')
    for name, expected in hashes.items():
        p = (root/name).resolve()
        if root not in p.parents or not p.is_file() or sha256(p) != expected:
            raise ValueError('Anchor resource changed or missing: '+name)
    for name, entry in manifest['files'].items():
        if hashes['policy/'+MODEL+'/'+name] != entry['sha256']:
            raise ValueError('Anchor model checksum mismatch: '+name)
    for field in ('binary', 'bound_config'):
        if value[field] not in hashes:
            raise ValueError('Unverified Anchor '+field)
    return manifest['files']['decoder.onnx']['sha256']


def python():
    return config().get('python', sys.executable)


def activate():
    root = Path(config()['root']).resolve()
    sys.path.insert(0, str(root))
    return root


def identity(value, digest):
    dependencies = sorted(ROOT.glob('*.py')) + sorted((ROOT.parent/'reference').glob('*.py'))
    dependencies += [ROOT/'parameters.json', ROOT/'default-operator-v6.json',
                     ROOT.parents[1]/'core/standing_pose.py',
                     ROOT.parents[1]/'robots/unitree_g1/telemetry.py',
                     ROOT.parents[1]/'robots/unitree_g1/bridge/command_packet.py']
    source = hashlib.sha256(b''.join(p.read_bytes() for p in dependencies)).hexdigest()
    return dict(model_sha256=digest, implementation_sha256=source,
                installation_sha256=hashlib.sha256(json.dumps(value['files'],sort_keys=True).encode()).hexdigest())


def check_installation(report):
    timing, probe = report['timing'], report['probe']
    if (timing['passed'] is not True or timing['synthetic'] is not True
            or timing['physical_motion'] is not False or timing['ticks'] < 150
            or timing['deadline_exceedances'] != 0 or not 0 < timing['latency_ms']['maximum'] < 40
            or probe['model'] != 'anchor1' or probe['physical_output'] is not False
            or probe['passed'] is not True or probe['failure']
            or probe['diagnostic']['error'] != 'OM control channel timeout'
            or not all(stage in probe['stages'] for stage in (
                ['planner', True, False], ['pose', True, False],
                ['operator_return', True, True], ['planner', True, True],
                ['skydive', True, False], ['page_action', True, False]))):
        raise ValueError('Anchor 1 onboard isolated tests incomplete')


def require_physical(model='anchor1', *, return_config=False):
    value = config()
    digest = validate(value)
    report = value.get('installation_checks')
    if model != 'anchor1' or not isinstance(report, dict):
        raise ValueError('Run Anchor 1 installation checks')
    if any(report.get(k) != v for k, v in identity(value, digest).items()):
        raise ValueError('Anchor 1 installation changed. Repeat installation checks')
    check_installation(report)
    numeric = report.get('numeric', {})
    if value.get('binary')==TRT_POLICY and not numeric.get('policy'):
        raise ValueError('Missing Anchor TensorRT policy comparison')
    if value.get('planner') in (TRT_PLANNER,TRT_POLICY) and numeric.get('planner',{}).get('passed') is not True:
        raise ValueError('Missing MotionBricks TensorRT comparison')
    if value.get('planner') and ['motionbricks', True, False] not in report['probe']['stages']:
        raise ValueError('Repeat Anchor installation checks with MotionBricks')
    return value if return_config else report
