"""Build the pinned upstream MotionBricks CPU path, without a robot SDK."""
from pathlib import Path
import hashlib
import os
import shutil
import tempfile

from onboardmimic.robots.unitree_g1.setup_support import run


def cpu_header(source):
    # Upstream includes TensorRT unconditionally, even for its CPU backend.
    # Remove only that backend in a temporary header. Never edit the checkout.
    if hashlib.sha256(source).hexdigest() != '4ce28111d7d0a34f0a8c5f76c43d7fb77012000e86d35a8c74fa8b2df9e60e92':
        raise ValueError('Unsupported MotionBricks source revision')
    text = source.decode()
    def omit(first, after):
        nonlocal text
        pos = text.index(first)
        text = text[:pos]+text[text.index(after,pos):]
    omit('#include "runtime_version.hpp"', '#include "planner_progress')
    omit('#include <TRTInference', 'class LocomotionPlannerMotionBricks')
    omit('    std::unique_ptr<TRTInferenceEngine>', '    std::array<float, 2304> raw_')
    omit('    static void CheckCUDA', '    void CheckContract')
    omit('if (use_tensorrt) InitializeTRT(config);', 'else {')
    text = text.replace('else {\n        Ort::SessionOptions', '{\n        Ort::SessionOptions')
    text = text.replace('trt_ ? "TensorRT GPU (TF32 off)" : ', '')
    omit('      if (trt_) {', '        std::vector<Ort::Value> inputs;')
    return text.replace('        std::vector<Ort::Value> inputs;', '      {\n        std::vector<Ort::Value> inputs;')


def build(root, ort):
    deploy = root/'deploy'
    core = deploy/'src/g1/g1_deploy_onnx_ref'
    binary = deploy/'target/release/om_motionbricks'
    binary.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
        work = Path(tmp)
        header = (core/'include/locomotion_planner_motionbricks.hpp').read_bytes()
        (work/'motionbricks_cpu.hpp').write_text(cpu_header(header))
        output = work/binary.name
        compiler = os.environ.get('CXX') or shutil.which('g++-10') or 'g++'
        # Eigen 3.3 on JP5 predates C++20's rewritten comparison operators.
        run([compiler,'-std=gnu++17','-O3','-DNDEBUG','-fno-fast-math',
             '-I'+str(work),'-I'+str(core/'include'),'-I'+str(deploy/'src'),
             '-isystem','/usr/include/eigen3','-isystem',ort/'include',
             Path(__file__).with_name('anchor_planner.cpp'),
             *(core/'src'/f for f in ('cnpy.cpp','fk.cpp','sparse_motion.cpp')),
             ort/'lib/libonnxruntime.so.1.16.3','-Wl,-rpath,$ORIGIN/../../thirdparty/'+ort.name+'/lib',
             '-lz','-pthread','-o',output],cwd=root)
        output.replace(binary)
    return binary
