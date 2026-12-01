"""Installed SONIC policy variants. Selection never starts a controller."""
import json
import os
import math
from pathlib import Path

VARIANTS = {
    'release': {'label': 'v1.0', 'directory': 'policy/release', 'gains': 'release.json', 'speed_limit_rad_s': 12.5},
    'sonic_v1_1': {'label': 'v1.1', 'directory': 'policy/sonic_v1_1', 'gains': 'sonic_v1_1.json', 'speed_limit_rad_s': 12.5},
    'low_latency': {'label': 'low latency', 'directory': 'policy/low_latency', 'gains': 'low_latency.json', 'speed_limit_rad_s': 18.0},
}


def variant(value):
    if not isinstance(value, str) or value not in VARIANTS:
        raise ValueError('未知 SONIC 模型')
    return VARIANTS[value]


def gain_profile(value):
    """Read a fresh version-owned profile, never a shared mutable gain array."""
    profile = json.loads((Path(__file__).parent/'gains'/variant(value)['gains']).read_text())
    if (set(profile) != {'schema', 'id', 'joint_order', 'kp', 'kd'} or
            type(profile['schema']) is not int or profile['schema'] != 1 or
            profile['id'] != value+'-gains-v1' or profile['joint_order'] != 'hardware'):
        raise ValueError('Invalid SONIC gain profile identity')
    for name in ('kp', 'kd'):
        values = profile[name]
        if (not isinstance(values, list) or len(values) != 29 or
                any(type(v) not in (int, float) or not math.isfinite(v) or not 0 < v <= 3.4028234663852886e38 for v in values)):
            raise ValueError('Invalid SONIC motor gains')
    return profile


def model_artifacts(value):
    """Pinned official artifacts for each independently qualified variant."""
    variant(value)
    records = json.loads((Path(__file__).parent/'model_artifacts.json').read_text())
    if value not in records:
        raise ValueError('No variant qualification recipe: '+value)
    return records[value]


def selection_path():
    from onboardmimic.core.paths import STATE
    return STATE / 'sonic-model.json'


def load_selection(path=None):
    path = Path(path) if path is not None else selection_path()
    if not path.exists():
        return 'release'
    value = json.loads(path.read_text())['model']
    variant(value)
    return value


def save_selection(value, path=None):
    variant(value)
    path = Path(path) if path is not None else selection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as stream:
        json.dump({'model': value}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def installed(deploy, value):
    folder = Path(deploy) / variant(value)['directory']
    names = ('model_encoder.onnx', 'model_decoder.onnx', 'observation_config.yaml',
             'encoder_model_encoder.trt', 'policy_model_decoder.trt')
    if not all((folder / name).is_file() for name in names):
        return False
    # New variants require successful target numerical and timing qualification.
    if value != 'release':
        try:
            report = json.loads((folder / 'qualification.json').read_text())
            return report.get('passed') is True and report.get('model') == value
        except (OSError, ValueError):
            return False
    return True


def describe(deploy, selected):
    return {'selected': selected, 'options': [
        {'id': key, 'label': item['label'], 'installed': installed(deploy, key)}
        for key, item in VARIANTS.items()]}
