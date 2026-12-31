import tempfile
import socket
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from onboardmimic.backends.anchor1 import resources as r
from onboardmimic.backends.anchor1.planner import Worker
from scripts.build_anchor_trt import planner_header, policy_source
from scripts.verify_anchor_trt import planner


class TensorRTTests(unittest.TestCase):
    def test_shared_channel_no_second_process(self):
        import numpy as np
        parent, native = socket.socketpair()
        with parent, native, patch('subprocess.Popen') as spawn:
            native.sendall(b'{"look_ahead_frames":2}\n')
            worker = Worker('/tmp',r.TRT_POLICY,parent)
            try:
                self.assertEqual(worker.tuning['look_ahead_frames'],2)
                worker.send({'tick':17})
                self.assertEqual(json.loads(native.recv(4096)),{'tick':17})
                self.assertIsNone(worker.receive())
                frames = np.zeros((61,5,7))
                frames[:,:,3] = 1.
                payload = b'61\n'+frames.tobytes()
                native.sendall(payload[:41])
                self.assertIsNone(worker.receive())
                native.sendall(payload[41:])
                np.testing.assert_array_equal(worker.receive(),frames)
                native.shutdown(socket.SHUT_WR)
                with self.assertRaises(OSError):
                    worker.receive()
                spawn.assert_not_called()
            finally:
                worker.close()

    def test_shared_requires_policy_and_channel(self):
        with self.assertRaises(ValueError):
            r.engine_files('anchor_offline_policy',r.TRT_POLICY)
        with self.assertRaises(ValueError):
            Worker('/tmp',r.TRT_POLICY)
        self.assertEqual(r.engine_files(r.TRT_POLICY,r.TRT_POLICY),
                         r.engine_files(r.TRT_POLICY,r.TRT_PLANNER))

    def test_rotation_rewrite_preserves_all_eight_frames(self):
        try:
            import onnx
            from onnx import helper as h, numpy_helper as nh
            from onnx.reference import ReferenceEvaluator
        except ImportError:
            self.skipTest('Offline model conversion needs ONNX')
        import numpy as np
        from scripts.convert_anchor_planner import gather_rotations
        inputs = [h.make_tensor_value_info(f'r{i}',onnx.TensorProto.FLOAT,[1,8,3,3]) for i in range(34)]
        nodes = [h.make_node('Unsqueeze',[x.name,'axis'],[x.name+'u']) for x in inputs]
        nodes.append(h.make_node('Concat',[x.name+'u' for x in inputs],['/pre/Concat_8_output_0'],axis=2))
        outputs = []
        for i,joint in enumerate([6,13,24,32],149):
            outputs.append(h.make_tensor_value_info(f'p{i}',onnx.TensorProto.FLOAT,[1,8,3,1]))
            nodes.append(h.make_node('MatMul',[f'r{joint}','v'],[f'p{i}'],name=f'/pre/MatMul_{i}'))
        graph = h.make_graph(nodes,'fk',inputs,outputs,[
            nh.from_array(np.array([-3],np.int64),'axis'),
            nh.from_array(np.array([[.1],[.2],[.3]],np.float32),'v')])
        model = h.make_model(graph,opset_imports=[h.make_opsetid('',17)])
        rng = np.random.default_rng(7)
        feed = {x.name:rng.normal(size=(1,8,3,3)).astype(np.float32) for x in inputs}
        before = ReferenceEvaluator(model).run(None,feed)
        gather_rotations(model)
        np.testing.assert_array_equal(before,ReferenceEvaluator(model).run(None,feed))

    def test_independent_backends(self):
        self.assertEqual(r.engine_files('anchor_offline_policy',r.PLANNER_BINARY),[])
        policy = r.engine_files(r.TRT_POLICY,r.PLANNER_BINARY)
        blocks = r.engine_files('anchor_offline_policy',r.TRT_PLANNER)
        self.assertEqual({Path(x).name for x in policy},{'encoder.engine','decoder.engine'})
        self.assertEqual({Path(x).name for x in blocks},
                         {'planner.engine','compare_motionbricks'})
        self.assertEqual(r.engine_files(r.TRT_POLICY,r.TRT_PLANNER),policy+blocks)
        with self.assertRaises(ValueError):
            Worker('/tmp','unexpected_planner')

    def test_pinned_sources(self):
        for generate in (planner_header,policy_source):
            with self.assertRaises(ValueError):
                generate(b'unvalidated revision')

    def test_incomplete_comparison_fails(self):
        with tempfile.TemporaryDirectory() as tmp, patch('scripts.verify_anchor_trt.subprocess.run'):
            folder = Path(tmp)
            (folder/'comparison.json').write_text('{"passed":true,"cases":[]}')
            with self.assertRaises(ValueError):
                planner(folder,folder)

    def test_numerical_results_required_for_admission(self):
        for selection in (dict(binary=r.TRT_POLICY),dict(planner=r.TRT_PLANNER)):
            cfg = dict(**selection,files={},installation_checks={})
            with patch.object(r,'config',return_value=cfg), patch.object(r,'validate'), \
                 patch.object(r,'identity',return_value={}), patch.object(r,'check_installation'):
                with self.assertRaisesRegex(ValueError,'TensorRT'):
                    r.require_physical()
