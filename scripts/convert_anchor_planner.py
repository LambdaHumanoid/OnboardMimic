"""Prepare the pinned static MotionBricks G1 graph for TensorRT 8.5 FP32."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from onboardmimic.backends.anchor1.resources import sha256

DIGEST = '9fa863534fb3d84bec8ac67f9e016d6d71cbbff9398a8d48f7d82c1bc98c9204'
ENDPOINTS = {f'/pre/MatMul_{index}':joint
             for index,joint in enumerate((6,13,24,32),149)}


def gather_rotations(model):
    """Take an exact slice of the FK stack instead of branching from four MatMuls.

    TRT 8.5 miscompiled those shared branches across the eight time samples.
    Require that each slice is the Unsqueeze of the original rotation itself.
    """
    import onnx
    graph = model.graph
    producer = {out:node for node in graph.node for out in node.output}
    constants = {t.name:t for t in graph.initializer}
    stack = '/pre/Concat_8_output_0'
    concat = producer[stack]
    if (concat.op_type!='Concat' or len(concat.input)!=34 or
            next(a.i for a in concat.attribute if a.name=='axis') not in (2,-3)):
        raise ValueError('Unexpected rotation stack')
    nodes = []
    changed = set()
    for node in graph.node:
        if node.name in ENDPOINTS:
            joint = ENDPOINTS[node.name]
            expand = producer[concat.input[joint]]
            axes = onnx.numpy_helper.to_array(constants[expand.input[1]])
            if (node.op_type!='MatMul' or expand.op_type!='Unsqueeze' or
                    expand.input[0]!=node.input[0] or axes.tolist() not in ([2],[-3])):
                raise ValueError('Unexpected endpoint rotation: '+node.name)
            key = node.name+'/joint'
            graph.initializer.append(onnx.numpy_helper.from_array(np.array(joint,np.int64),key))
            nodes.append(onnx.helper.make_node('Gather',[stack,key],[key+'_rotation'],
                                               axis=2,name=key+'_rotation'))
            node.input[0] = key+'_rotation'
            changed.add(node.name)
        nodes.append(node)
    if changed!=ENDPOINTS.keys():
        raise ValueError('Missing endpoint branch')
    graph.ClearField('node')
    graph.node.extend(nodes)
    onnx.checker.check_model(model)


def convert(source, output):
    if sha256(source)!=DIGEST or output.exists():
        raise ValueError('Expected pinned MotionBricks model and new output path')
    import onnx
    expand = Path(__file__).resolve().parents[1]/'onboardmimic/backends/sonic/deploy/onboard/convert_layernorm.py'
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp)/'planner.onnx'
        subprocess.run([sys.executable,expand,source,path],check=True)
        model = onnx.load(path)
        gather_rotations(model)
        onnx.save(model,path)
        path.replace(output)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    convert(args.source,args.output)
