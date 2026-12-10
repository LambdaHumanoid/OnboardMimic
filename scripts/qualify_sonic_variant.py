"""Qualify model-only SONIC variant artifacts; never starts a robot controller.

Input folder contains official ONNX/config, engines/*_fp32.engine, numerical.json
and native-benchmark.json from deploy/onboard/native_benchmark.cpp. Run on the target
Jetson after numerical comparison. Output remains a separate deployment asset.
"""
import argparse
import hashlib
import json
from pathlib import Path

from onboardmimic.backends.sonic.runtime_assets import digest_file, gpu_name
from onboardmimic.backends.sonic.source_validation import check_timing

from onboardmimic.backends.sonic.variants import model_artifacts


def check_native_timing(native):
    """Validate the production stream contract and unchanged cycle budgets."""
    if native.get('priority_streams') is not True or native.get('cuda_stream_flags') != 'nonblocking':
        raise ValueError('Benchmark must match production stream configuration')
    timing = dict(duration_s=native['duration_s'],motor_output=native['motor_output'],
                  planner_present=True, errors=[], results={
        'encoder_decoder':dict(completion_from_deadline=native['policy']['completion']),
        'planner':dict(completion_from_deadline=native['planner']['completion'])})
    if timing.get('duration_s', 0) < 120 or timing.get('motor_output') is not False:
        raise ValueError('Require at least 120 seconds of model-only target timing')
    check_timing(timing)


def qualify(folder, variant_id="sonic_v1_1"):
    recipe = model_artifacts(variant_id)
    hashes_official = recipe["sha256"]
    import tensorrt
    folder = Path(folder)
    target = folder/'qualification.json'
    target.unlink(missing_ok=True)
    for name, expected in hashes_official.items():
        if digest_file(folder/name) != expected:
            raise ValueError('Official artifact mismatch: '+name)
    numerical = json.loads((folder/'numerical.json').read_text())
    if (len(numerical) != 2 or {r['model'] for r in numerical} != {'encoder','decoder'}
            or not all(r['passed'] is True and r['cases'] >= 12 for r in numerical)):
        raise ValueError('Target numerical comparison must pass for both models')
    for row in numerical:
        if row.get('engine_sha256') != digest_file(folder/'engines'/(row['model']+'_fp32.engine')):
            raise ValueError('Numerical evidence does not match engine')
    native = json.loads((folder/'native-benchmark.json').read_text())
    check_native_timing(native)
    gpu = gpu_name()
    hashes = dict(hashes_official)
    for kind, prefix in [('encoder','encoder_'),('decoder','policy_')]:
        raw = folder/'engines'/f'{kind}_fp32.engine'
        digest = hashlib.sha256((hashes_official[f'model_{kind}.onnx']+gpu).encode()).hexdigest()
        header = hashlib.sha256((digest+'0').encode()).hexdigest().encode()
        cache = folder/f'{prefix}model_{kind}.trt'
        with raw.open('rb') as source, cache.open('wb') as dest:
            dest.write(header)
            for block in iter(lambda:source.read(1024*1024),b''): dest.write(block)
        hashes[cache.name] = digest_file(cache)
    report = dict(schema=1, model=variant_id, passed=True, revision=recipe['revision'],
                  gpu=gpu, tensorrt=tensorrt.__version__, sha256=hashes,
                  numerical=numerical, benchmark=native, motor_validation=False)
    target.write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument("--model", choices=("sonic_v1_1", "low_latency"), default="sonic_v1_1")
    args=parser.parse_args()
    print(json.dumps(qualify(args.folder,args.model),indent=2))
