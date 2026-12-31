"""Configure the Anchor installation and verify it without motor output."""
import argparse
from onboardmimic.backends.anchor1.resources import (
    PLANNER_BINARY, PLANNER_FILES, TRT_PLANNER, TRT_POLICY, engine_files, sha256)
import json
from pathlib import Path
import subprocess
import sys
from scripts.check_anchor1 import check
from onboardmimic.backends.anchor1.resources import REVISION, MODEL, REST_JOINTS, runtime_library


def configure(root, binary, bound_config, output, interpreter, *, planner_trt=False, shared=False):
    root = Path(root).resolve()
    if Path(binary).resolve()!=root/TRT_POLICY and Path(binary).name not in ('anchor_offline_policy','anchor_offline_policy_trt'):
        raise ValueError('Only the inference-only Anchor executable is supported')
    revision = subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    if revision != REVISION:raise ValueError('Unexpected Anchor source revision')
    if subprocess.check_output(['git','-C',str(root),'diff','HEAD','--'],text=True):
        raise ValueError('Anchor tracked source differs from pinned revision')
    files = subprocess.check_output(['git','-C',str(root),'ls-files','-z']).decode().split('\0')
    model = json.loads((root/'policy'/MODEL/'model_manifest.json').read_text())
    files += ['policy/'+MODEL+'/'+name for name in model['files']]
    relative = lambda p:str(Path(p).resolve().relative_to(root))
    files.append(REST_JOINTS)
    if Path(binary).name == 'anchor_offline_policy' or relative(binary)==TRT_POLICY:
        files.append(runtime_library())
    files += [relative(binary),relative(bound_config)]
    planner = TRT_PLANNER if planner_trt else PLANNER_BINARY
    if shared:
        planner = TRT_POLICY
    if shared or planner_trt or (root/planner).is_file():
        files.extend([planner, runtime_library(), *PLANNER_FILES])
    files.extend(engine_files(relative(binary),planner))
    hashes = {}
    for name in sorted(set(files)-{''}):
        path = root/name
        if path.is_symlink():raise ValueError('Symlink in Anchor installation: '+name)
        hashes[name] = sha256(path)
    for name,entry in model['files'].items():
        if hashes['policy/'+MODEL+'/'+name] != entry['sha256']:raise ValueError('Model hash mismatch: '+name)
    value=dict(schema=1,revision=REVISION,root=str(root),binary=relative(binary),
        bound_config=relative(bound_config),python=str(Path(interpreter).absolute()),files=hashes)
    if planner in hashes:value['planner']=planner
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise ValueError('Choose a new installation manifest path')
    return check(output, value)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('root','binary','bound-config','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--python',default=sys.executable)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--planner-trt',action='store_true')
    mode.add_argument('--shared',action='store_true')
    a=p.parse_args();configure(a.root,a.binary,a.bound_config,a.output,a.python,planner_trt=a.planner_trt,shared=a.shared)
    print('Anchor installation manifest: '+str(a.output))
