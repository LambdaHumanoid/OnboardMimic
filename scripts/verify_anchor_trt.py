"""Numerical checks against the pinned Anchor fixtures. Offline only."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess

import numpy as np

from onboardmimic.backends.anchor1.resources import MODEL, PLANNER_MODEL, TRT_POLICY, sha256


def policy(root, bound, binary):
    folder = root/'policy'/MODEL
    manifest = json.loads((folder/'numeric_manifest.json').read_text())
    fixture = folder/'numeric_fixture.npz'
    if sha256(fixture) != manifest['fixture']['sha256']:
        raise ValueError('Anchor fixture checksum mismatch')
    results = {}
    with np.load(fixture,allow_pickle=False) as data:
        for source in ('reference','reconstructed'):
            argv = [binary,'--numeric',folder/'encoder.onnx',folder/'decoder.onnx',
                    folder/'g1_29dof_validated_v1.xml',bound,'relocate',source]
            requests = [dict(encoder_input=x.tolist(), decoder_input=y.tolist(),use_encoded_token=use)
                        for use in (False,True)
                        for x,y in zip(data['encoder_input'],data['decoder_'+source+'_input'])]
            batch = ''.join(json.dumps(item)+'\n' for item in requests)
            lines = subprocess.check_output(argv,input=batch,text=True,timeout=120).splitlines()
            meta = json.loads(lines[0])
            if len(lines)!=33 or meta['error_source']!=source or meta['backend']!='tensorrt_fp32':
                raise ValueError('Unexpected Anchor numeric output')
            rows = [json.loads(line) for line in lines[1:]]
            for name in ('token','action','feedback_reconstructed_near','feedback_selected_near','feedback_error'):
                key = 'native_token' if name=='token' else source+'_native_'+name
                expected = np.tile(data[key],(2,1))
                actual = np.array([row[name] for row in rows],dtype=np.float32)
                if actual.shape!=expected.shape or not np.isfinite(actual).all():
                    raise ValueError('Invalid Anchor numeric output '+key)
                error = float(np.max(np.abs(expected-actual)))
                if name=='token' and expected.tobytes()!=actual.tobytes():
                    raise ValueError('Anchor token mismatch')
                if error>1.e-4:
                    raise ValueError(f'{key} max error {error}')
                results[source+'.'+name] = error
    return results


def planner(root, report_dir):
    binary = root/'deploy/target/release/compare_motionbricks'
    subprocess.run([binary,root/PLANNER_MODEL,report_dir],check=True,timeout=300)
    report = json.loads((report_dir/'comparison.json').read_text())
    if not report['passed'] or len(report['cases'])!=155:
        raise ValueError('Incomplete MotionBricks comparison')
    for name in ('ort_ms','trt_ms'):
        times = [case[name] for case in report['cases'] if case[name]>0]
        report[name] = dict(median=statistics.median(times),maximum=max(times))
    report['cases'] = len(report['cases'])
    return report


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--policy-config',type=Path)
    p.add_argument('--planner-report',type=Path)
    args = p.parse_args()
    if args.policy_config:
        print(json.dumps(policy(args.root,args.policy_config,args.root/TRT_POLICY)))
    if args.planner_report:
        print(json.dumps(planner(args.root,args.planner_report)))
    if not args.policy_config and not args.planner_report:
        p.error('Select a numerical test')
