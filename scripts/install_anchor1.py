"""Build Anchor's inference-only CPU policy in an isolated runtime directory."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

from onboardmimic.backends.anchor1.resources import REVISION, MODEL, REST_JOINTS, PLANNER_FILES, PLANNER_MODEL, sha256
from onboardmimic.robots.unitree_g1.setup_support import require_idle, run
from scripts.configure_anchor1 import configure
from scripts.build_anchor_planner import build as build_planner

REPO = 'https://github.com/ArchonRobotics/anchor.git'
# Pinned in the matching upstream scripts/prepare_dependencies.py.
ORT = {
    'x86_64': ('x64', 'b072f989d6315ac0e22dcb4771b083c5156d974a3496ac3504c77f4062eb248e'),
    'aarch64': ('aarch64', '784dbef93b40196aa668d29d78294a81c0d21361d36530b817bb24d87e8730e8'),
}


def digest(path):
    return sha256(path)


def acquire(cache, url, expected, offline):
    path = cache/url.rsplit('/', 1)[1]
    if not path.exists():
        if offline:
            raise ValueError('Missing offline file: '+str(path))
        cache.mkdir(parents=True, exist_ok=True)
        print('Downloading / 下载', path.name, flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp)/path.name
            with urllib.request.urlopen(url, timeout=90) as src, part.open('wb') as out:
                shutil.copyfileobj(src, out)
            if digest(part) != expected:
                raise ValueError('Download checksum mismatch: '+path.name)
            part.replace(path)
    elif digest(path) != expected:
        raise ValueError('Cached file checksum mismatch: '+str(path))
    return path


def extract(archive, member, target, expected=None):
    # Never unpack arbitrary archive paths, links, or executable permissions.
    info = archive.getmember(member)
    if not info.isfile():
        raise ValueError('Expected a regular file: '+member)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        part = Path(tmp)/'resource'
        with archive.extractfile(info) as src, part.open('xb') as stream:
            shutil.copyfileobj(src,stream,1024*1024)
        if expected and digest(part) != expected:
            raise ValueError('Resource checksum mismatch: '+member)
        if target.exists() or target.is_symlink():
            if target.is_symlink() or digest(target) != digest(part):
                raise ValueError('Existing resource differs: '+str(target))
            return
        os.link(part,target)


def checkout(root, offline):
    if not (root/'.git').is_dir():
        if offline:
            raise ValueError('Missing offline Git checkout: '+str(root))
        if root.exists() and any(root.iterdir()):
            raise ValueError('Use an empty Anchor directory')
        run(['git', 'init', str(root)])
    if subprocess.run(['git','rev-parse','--verify','HEAD'], cwd=root,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode and not offline:
        run(['git','fetch','--depth=1',REPO,REVISION], cwd=root)
        run(['git','checkout','--detach',REVISION], cwd=root)
    if (subprocess.check_output(['git','rev-parse','HEAD'], cwd=root, text=True).strip()!=REVISION
            or subprocess.check_output(['git','diff','HEAD','--'], cwd=root)):
        raise ValueError('Expected a clean Anchor checkout at '+REVISION)


def resources(root, cache, offline):
    release = json.loads((root/'config/resource_downloads.json').read_text())['release']
    url = 'https://huggingface.co/ArchonRobotics/anchor/resolve/'+release['revision']+'/'
    policy = root/'policy'/MODEL
    manifest = json.loads((policy/'model_manifest.json').read_text())
    for name in (MODEL+'_policy.tar.gz', 'anchor_assets.tar.gz', 'anchor_planner.tar.gz'):
        path = acquire(cache, url+name, release['archives'][name]['sha256'], offline)
        with tarfile.open(path) as archive:
            if name == 'anchor_planner.tar.gz':
                for member in PLANNER_FILES:
                    extract(archive,member,root/member)
            elif name == 'anchor_assets.tar.gz':
                extract(archive, REST_JOINTS, root/REST_JOINTS,
                        json.loads((root/'config/runtime_resources.json').read_text())['entries'][REST_JOINTS]['sha256'])
            else:
                for f in ('encoder.onnx','decoder.onnx','numeric_fixture.npz'):
                    extract(archive,'policy/'+MODEL+'/'+f,policy/f,manifest['files'][f]['sha256'])
    tag, sha = ORT[platform.machine()]
    base = 'onnxruntime-linux-'+tag+'-1.16.3'
    path = acquire(cache,'https://github.com/microsoft/onnxruntime/releases/download/v1.16.3/'+base+'.tgz',sha,offline)
    ort = root/'deploy/thirdparty'/base
    with tarfile.open(path) as archive:
        for member in archive.getnames():
            rel = Path(member).relative_to(base)
            if '..' in rel.parts:
                raise ValueError('Invalid archive path')
            if (rel.suffix == '.h' and rel.parent == Path('include')) or str(rel)=='lib/libonnxruntime.so.1.16.3':
                extract(archive,member,ort/rel)
    return ort


def policy_headers(include, work):
    # GCC 10 has span but lacks bit_cast. Keep the upstream exponent checks
    # bit-for-bit identical and leave the checked-out sources untouched.
    for name in ('feedback_model_contract.hpp','feedback_deployment.hpp','feedback_diagnostics.hpp'):
        text = (include/name).read_text()
        if 'std::bit_cast' in text:
            text = text.replace('std::bit_cast','om_bit_copy')
            text = '''#pragma once
#include <cstring>
#ifndef OM_BIT_COPY_DEFINED
#define OM_BIT_COPY_DEFINED
template<class To, class From> inline To om_bit_copy(From value) {
    static_assert(sizeof(To)==sizeof(From));
    To bits;
    std::memcpy(&bits,&value,sizeof(bits));
    return bits;
}
#endif
''' + text
        (work/name).write_text(text)


def build(root, ort, python):
    from scripts.anchor_token_source import with_replay
    # Same five translation units as upstream deploy/offline/CMakeLists.txt.
    # Keep production DDS, Planner and motor writers out of the binary.
    deploy = root/'deploy'
    core = deploy/'src/g1/g1_deploy_onnx_ref'
    binary = deploy/'target/release/anchor_offline_policy'
    binary.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
        output = Path(tmp)/binary.name
        source = Path(tmp)/'policy.cpp'
        source.write_text(with_replay((deploy/'offline/offline_policy.cpp').read_bytes()))
        compiler = os.environ.get('CXX') or shutil.which('g++-10') or 'g++'
        if subprocess.check_output([compiler,'-dumpversion'],text=True).strip().split('.')[0]=='10':
            policy_headers(core/'include',Path(tmp))
        run([compiler,'-std=gnu++2a','-O3','-DNDEBUG','-fno-fast-math',
             '-I'+tmp,'-I'+str(core/'include'),'-I'+str(deploy/'src'),'-isystem',ort/'include',
             '-I'+str(deploy/'offline'),source,
             *(core/'src'/f for f in ('fk.cpp','sparse_observation.cpp','state_logger.cpp','file_sink.cpp')),
             ort/'lib/libonnxruntime.so.1.16.3','-Wl,-rpath,$ORIGIN/../../thirdparty/'+ort.name+'/lib',
             '-pthread','-o',output],cwd=root)
        output.replace(binary)
    with tempfile.TemporaryFile(mode='w+') as stdout:
        run([python,deploy/'scripts/bind_feedback_runtime.py','--config',root/'policy'/MODEL/'observation_config.yaml',
             '--output-dir',deploy/'build-om-cpu/runtime_configs','--encoder-backend','tensorrt'],cwd=root,stdout=stdout)
        stdout.seek(0)
        bound = Path(stdout.read().strip())
    return binary, bound


def build_gpu_planner(root, python):
    """Build only MotionBricks on the target. Keep the validated CPU WBC."""
    repo = Path(__file__).resolve().parents[1]
    converter = repo/'.venv/bin/python'
    output = root/'deploy/target/release'
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        graph = Path(tmp)/'planner.onnx'
        engine = Path(tmp)/'planner.engine'
        run([converter, '-m', 'scripts.convert_anchor_planner', root/PLANNER_MODEL, graph], cwd=repo)
        major = subprocess.check_output([converter, '-c',
            'import tensorrt; print(tensorrt.__version__.split(".")[0])'], text=True).strip()
        if major not in ('8', '10'):
            raise ValueError('Unsupported MotionBricks TensorRT version: '+major)
        run([os.environ.get('TRTEXEC', '/usr/src/tensorrt/bin/trtexec'),
             '--onnx='+str(graph), '--noTF32', '--buildOnly' if major=='8' else '--skipInference',
             '--memPoolSize=workspace:1536', '--saveEngine='+str(engine)], cwd=repo)
        for kind in ('planner', 'comparison'):
            run([python, '-m', 'scripts.build_anchor_trt', root, output, kind], cwd=repo)
        require_idle()
        engine.replace(output/'planner.engine')


def install(destination, python=None, cache=None, offline=False):
    require_idle()
    destination = Path(destination).resolve()
    root = destination/'upstream'
    destination.mkdir(parents=True,exist_ok=True)
    checkout(root,offline)
    ort = resources(root,Path(cache) if cache else destination/'downloads',offline)
    if not python:
        python = destination/'venv/bin/python'
        if not python.exists():
            if offline:
                raise ValueError('Provide --anchor-python with a prepared offline Python environment')
            if shutil.which('python3.10'):
                run(['python3.10','-m','venv',destination/'venv'])
            else:
                # JP5 uses Python 3.8 for ROS. Keep the policy interpreter local.
                tools = destination/'bootstrap'
                run(['python3','-m','venv',tools])
                run([tools/'bin/python','-m','pip','install','uv==0.8.22'])
                env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(destination/'python'))
                run([tools/'bin/uv','venv','--seed','--managed-python','--python','3.10',
                     destination/'venv'],env=env)
        if not offline:
            run([python,'-m','pip','install','numpy==1.24.4','scipy==1.10.1','pyzmq==25.1.2','msgpack==1.0.8','PyYAML==6.0.3'])
            index = ['--index-url','https://download.pytorch.org/whl/cpu'] if platform.machine()=='x86_64' else []
            run([python,'-m','pip','install',*index,'torch==2.5.1'])
    python = Path(python).absolute()
    run([python,'-c','import sys,numpy,scipy,zmq,msgpack,torch,yaml; '
         'sys.version_info >= (3,10) or sys.exit("Anchor 1 requires Python 3.10+")'])
    binary,bound = build(root,ort,python)
    planner_trt = platform.machine() == 'aarch64'
    if planner_trt:
        build_gpu_planner(root,python)
    else:
        build_planner(root,ort)
    path = destination/'anchor.json'
    require_idle()
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        candidate = Path(tmp)/'anchor.json'
        configure(root,binary,bound,candidate,python,planner_trt=planner_trt)
        require_idle()
        candidate.replace(path)
    return path
