"""Build inference-only adapters in a separate Anchor tree with prebuilt FP32 engines."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from scripts.build_anchor_planner import cpu_header
from scripts.install_anchor1 import policy_headers
from onboardmimic.backends.anchor1.resources import MODEL


def replace_block(text, start, end, replacement):
    left = text.index(start)
    right = text.index(end, left)
    return text[:left]+replacement+text[right:]


def planner_header(source):
    text = cpu_header(source)
    text = text.replace('    std::unique_ptr<Ort::Session> session_;',
        '    std::unique_ptr<Ort::Session> session_;\n    std::unique_ptr<om_anchor::Network> gpu_;')
    text = text.replace('      {\n        Ort::SessionOptions', """
      if (use_tensorrt) {
        gpu_.reset(new om_anchor::Network{"planner.engine",{
          {"context_qpos",{1,4,36}}, {"target_qpos",{1,4,36}},
          {"has_global_root_values",{1,8},om_anchor::Type::kINT32},
          {"has_local_root_values",{1,8},om_anchor::Type::kINT32},
          {"has_local_poses",{1,8},om_anchor::Type::kINT32},
          {"allowed_pred_num_tokens",{1,11},om_anchor::Type::kINT32},
          {"pred_qpos",{1,64,36}}, {"pred_num_tokens",{1},om_anchor::Type::kINT32},
          {"pred_foot_contacts",{1,64,4}}},6,false});
      } else {
        Ort::SessionOptions""")
    text = text.replace('      {\n        std::vector<Ort::Value> inputs;', """
      if (gpu_) {
        gpu_->run({input_context_.data(),target_.data(),global_mask_.data(),local_mask_.data(),
                   pose_mask.data(),tokens_.data()}, {raw_.data(),&predicted_tokens_,contacts_.data()});
      } else {
        std::vector<Ort::Value> inputs;""")
    if 'gpu_->run' not in text or 'gpu_.reset' not in text:
        raise ValueError('Unexpected MotionBricks adapter')
    return '#include "anchor_trt.hpp"\n'+text.replace('"ONNX Runtime CPU"',
        '(gpu_ ? "TensorRT GPU (FP32)" : "ONNX Runtime CPU")')


def policy_source(source):
    from scripts.anchor_token_source import with_replay
    if hashlib.sha256(source).hexdigest() != '7c3fd1e655acb7b3452cb166bf38109892ea3f7613c6803598f5c53dcf94815d':
        raise ValueError('Unsupported Anchor policy source revision')
    text = replace_block(with_replay(source), 'class Engine {', '#endif\n// Keep the optional',
                         '#include "anchor_trt_policy.hpp"\n')
    for marker, replacement in (
            ('while(std::getline(std::cin,line)) {',
             'while(std::getline(std::cin,line)) { om_tick::trace.begin(tick);'),
            ('const auto request=json::parse(line);',
             'const auto request=json::parse(line); om_tick::trace.mark(2);'),
            ('protocol<<result.dump()<<std::endl;',
             'om_tick::trace.mark(3); auto payload=result.dump(); om_tick::trace.mark(4);'
             'protocol<<payload<<std::endl; om_tick::trace.mark(5);')):
        if text.count(marker) != 1:
            raise ValueError('Missing Anchor timing boundary: '+marker)
        text = text.replace(marker, replacement)
    return text.replace('"onnxruntime_cpu"', '"tensorrt_fp32"')


def build(root, output, kind):
    deploy = root.resolve()/'deploy'
    core = deploy/'src/g1/g1_deploy_onnx_ref'
    ort = deploy/'thirdparty/onnxruntime-linux-aarch64-1.16.3'
    compiler = os.environ.get('CXX') or shutil.which('g++-10') or 'g++'
    scripts = Path(__file__).resolve().parent
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        extra = []
        if kind in ('planner','comparison','shared'):
            source = work/'planner.cpp'
            if kind == 'comparison':
                source.write_text((core/'acceptance_tests/motionbricks_backends.cpp').read_text()
                                  .replace('locomotion_planner_motionbricks.hpp','motionbricks_cpu.hpp'))
            else:
                wrapper = (scripts/'anchor_planner.cpp').read_text()
                if wrapper.count('planner(env,alloc,config);')!=1:
                    raise ValueError('Unexpected planner wrapper')
                source.write_text(wrapper.replace('planner(env,alloc,config);','planner(env,alloc,config,true);'))
            header = (core/'include/locomotion_planner_motionbricks.hpp').read_bytes()
            (work/'motionbricks_cpu.hpp').write_text(planner_header(header))
            units = ['cnpy','fk','sparse_motion']
            name = 'om_motionbricks_trt' if kind=='planner' else 'compare_motionbricks'
        if kind in ('policy','shared'):
            if kind=='shared':
                planner_source = source
            source = work/'policy.cpp'
            text = policy_source((deploy/'offline/offline_policy.cpp').read_bytes())
            if kind=='shared':
                marker = 'protocol<<metadata.dump()<<std::endl;'
                if text.count(marker)!=1: raise ValueError('Missing policy startup')
                text = '#include "anchor_shared.hpp"\n'+text.replace(marker,
                    'SharedPlanner planner_service; metadata["shared_planner"]=planner_service.active();'+marker)
            source.write_text(text)
            policy_headers(core/'include',work)
            units = ['fk','sparse_observation','state_logger','file_sink']
            name = 'om_anchor_policy_trt'
        flags = ['-O3','-DNDEBUG','-fno-fast-math','-I'+tmp,'-I'+str(scripts),'-I'+str(core/'include'),
            '-I'+str(deploy/'src'),'-I'+str(deploy/'offline'),'-isystem','/usr/include/eigen3',
            '-isystem',ort/'include','-isystem','/usr/local/cuda/include']
        if kind=='shared':
            # JP5 Eigen requires C++17 for the planner, the policy uses std::span.
            for unit in (planner_source,core/'src/cnpy.cpp',core/'src/sparse_motion.cpp'):
                obj = work/(unit.stem+'.o')
                subprocess.run([compiler,'-std=gnu++17',*flags,'-DOM_SHARED_PLANNER',
                                '-pthread','-c',unit,'-o',obj],check=True)
                extra.append(obj)
        subprocess.run([compiler,'-std=gnu++2a' if kind in ('policy','shared') else '-std=gnu++17',*flags,*extra,source,
            *(core/'src'/(u+'.cpp') for u in units),ort/'lib/libonnxruntime.so.1.16.3',
            '-Wl,-rpath,$ORIGIN/../../thirdparty/'+ort.name+'/lib','-L/usr/local/cuda/lib64',
            '-lnvinfer','-lcudart','-lz','-pthread','-o',work/name],check=True)
        (work/name).replace(output/name)


def engines(root, output, planner):
    """Build on the target GPU, in an isolated candidate directory."""
    output.mkdir(exist_ok=True,parents=True)
    models = root/'policy'/MODEL
    assets = [('encoder',models/'encoder.onnx',327),('decoder',models/'decoder.onnx',1319)]
    assets.append(('planner',planner,None))
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        for name,model,width in assets:
            engine = work/(name+'.engine')
            command = [os.environ.get('TRTEXEC','/usr/src/tensorrt/bin/trtexec'),
                       '--onnx='+str(model),'--noTF32','--buildOnly','--memPoolSize=workspace:1536',
                       '--saveEngine='+str(engine),'--timingCacheFile='+str(work/'timing.cache')]
            if width:
                command.append('--shapes=obs_dict:1x'+str(width))
            subprocess.run(command,check=True)
        for path in work.glob('*.engine'):
            path.replace(output/path.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('kind',choices=['planner','policy','shared','comparison','engines'])
    parser.add_argument('--planner-onnx',type=Path)
    args = parser.parse_args()
    if args.kind=='engines':
        if not args.planner_onnx:
            parser.error('Supply --planner-onnx from scripts.convert_anchor_planner')
        engines(args.root,args.output,args.planner_onnx)
    else:
        build(args.root,args.output,args.kind)
