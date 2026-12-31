"""Check the installed policy with synthetic feedback and a pipe-only bridge."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from onboardmimic.backends.anchor1 import resources
from onboardmimic.deployment.activate import atomic

ROOT = Path(__file__).resolve().parents[1]


def check(output, value):
    output = Path(output).resolve()
    config = dict(value)
    for key in ('acceptance', 'supervised_session', 'installation_checks'):
        config.pop(key, None)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        candidate = work/'anchor.json'
        candidate.write_text(json.dumps(config))
        env = dict(os.environ, OM_ANCHOR_CONFIG=str(candidate),
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        def run(*args):
            return subprocess.check_output(args, cwd=ROOT, env=env, text=True)

        interpreter = config['python']
        verify = ('from onboardmimic.backends.anchor1 import resources as r; '
                  'import json; print(json.dumps(r.identity(r.config(),r.validate())))')
        identity = json.loads(run(interpreter, '-c', verify))
        numeric = {}
        root = Path(config['root'])
        def compare(*args):
            return json.loads(run(interpreter,'-m','scripts.verify_anchor_trt',root,*args).splitlines()[-1])
        if config['binary']==resources.TRT_POLICY:
            numeric['policy'] = compare('--policy-config',root/config['bound_config'])
        if config.get('planner') in (resources.TRT_PLANNER,resources.TRT_POLICY):
            numeric['planner'] = compare('--planner-report',work/'comparison')
        if numeric:
            print('Anchor TensorRT comparison',json.dumps(numeric),flush=True)
        # Recheck the actual operator mapping imports when the interpreter or
        # dependencies have changed since installation. No PICO service starts.
        run(interpreter, '-c',
            'import sys, yaml; '
            'sys.version_info >= (3,10) or sys.exit("Anchor 1 requires Python 3.10+"); '
            'from onboardmimic.backends.anchor1.resources import activate; activate(); '
            'from deploy.utils.teleop.pico_smpl_fk import smpl_rest_joints; '
            'from deploy.utils.teleop.sparse_human import SparseCausalWindow, HumanToHPrimeMapper; '
            'from onboardmimic.backends.anchor1.skeleton import load_profile; '
            'smpl_rest_joints(); load_profile()')
        sink = work/'protected_sink'
        run('g++', '-std=c++17', '-O2', '-I.', 'tests/reference_wbc/protected_sink.cpp', '-o', sink)
        timing = json.loads(run(interpreter, '-m', 'tests.anchor1.native_smoke').splitlines()[-1])
        print("Anchor 1 timing (ms):", timing["latency_ms"],
              "ticks >20 ms:", timing["cycle_overruns"],
              "ticks >=40 ms:", timing["deadline_exceedances"], flush=True)
        print("Anchor 1 slowest tick / 最慢帧:", json.dumps(timing['slowest']), flush=True)
        if timing["deadline_exceedances"]:
            raise ValueError("Anchor 1 exceeded the 40 ms inference deadline during installation")
        probe = work/'probe.json'
        result = subprocess.run([interpreter, '-m', 'tests.reference_wbc.runner_probe', '--model', 'anchor1',
                        '--sink', sink, '--output', probe, '--selected-feedback'], cwd=ROOT, env=env, check=False)
        if result.returncode:
            if probe.exists():
                failure = json.loads(probe.read_text())[0]
                reason = (failure.get("diagnostic") or {}).get("error") or failure.get("failure")
                raise ValueError("Anchor 1 protected runner check failed: " + str(reason))
            result.check_returncode()
        report = dict(identity, timing=timing, probe=json.loads(probe.read_text())[0])
        if numeric:
            report['numeric'] = numeric
        diagnostic = report["probe"]["diagnostic"]
        report["probe"]["diagnostic"] = {"error": diagnostic["error"]}
        resources.check_installation(report)
        config['installation_checks'] = report
        candidate.write_text(json.dumps(config))
        run(interpreter, '-c', 'from onboardmimic.backends.anchor1.resources import require_physical; require_physical()')
        atomic(output, json.dumps(config, indent=2)+'\n')
        print('Anchor 1 installation checks passed:', timing['latency_ms'])
        return config


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installation', type=Path)
    parser.add_argument('--python', type=Path, help='Verify a replacement policy interpreter before saving')
    args = parser.parse_args()
    config = json.loads(args.installation.read_text())
    if args.python:
        config['python'] = str(args.python.absolute())
    check(args.installation, config)
