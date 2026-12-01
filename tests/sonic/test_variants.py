import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from onboardmimic.backends.sonic import variants
from onboardmimic.backends.sonic.adapter import SonicBackend, controller_args
from onboardmimic.backends.sonic.runtime_assets import CACHES, validate_caches
from tests.fixtures import NativeLifecycle


class VariantsTest(unittest.TestCase):
    def test_selection_roundtrip_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'selection.json'
            self.assertEqual(variants.load_selection(path), 'release')
            variants.save_selection('sonic_v1_1', path)
            self.assertEqual(variants.load_selection(path), 'sonic_v1_1')
            for value in ('../../evil', '', None, ['release']):
                with self.assertRaises(ValueError): variants.save_selection(value, path)
            self.assertEqual(variants.load_selection(path), 'sonic_v1_1')

    def test_all_launch_paths_follow_selected_model(self):
        args = controller_args(Path('/deploy/onboard'), 'eth0', model='sonic_v1_1')
        self.assertIn('policy/sonic_v1_1/model_decoder.onnx', args)
        self.assertIn('policy/sonic_v1_1/model_encoder.onnx', args)
        self.assertIn('policy/sonic_v1_1/observation_config.yaml', args)
        self.assertIn('--zmq-robot-cmd-port', args)
        self.assertIn('--zmq-robot-lowcmd-udp-port', args)
        self.assertIn('planner/target_vel/V2/planner_orin_compatible.onnx', args)

    def test_qualified_assets_and_cache_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); policy=root/'policy/sonic_v1_1'
            for model,cache in CACHES:
                model=model.replace('policy/release','policy/sonic_v1_1')
                cache=cache.replace('policy/release','policy/sonic_v1_1')
                (root/model).parent.mkdir(parents=True,exist_ok=True)
                (root/model).write_bytes(b'model')
                digest=hashlib.sha256(b'model').hexdigest()
                digest=hashlib.sha256((digest+'testGPU').encode()).hexdigest()
                (root/cache).write_bytes(hashlib.sha256((digest+'0').encode()).hexdigest().encode()+b'engine')
            (policy/'observation_config.yaml').write_text('observations: []')
            self.assertFalse(variants.installed(root,'sonic_v1_1'))
            hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in policy.iterdir()}
            (policy/'qualification.json').write_text(json.dumps(dict(model='sonic_v1_1',passed=True,sha256=hashes)))
            self.assertTrue(variants.installed(root,'sonic_v1_1'))
            self.assertTrue(validate_caches(root,'testGPU',model='sonic_v1_1')['validated'])
            (policy/'model_decoder.onnx').write_bytes(b'wrong-model')
            with self.assertRaisesRegex(RuntimeError,'qualification'):
                validate_caches(root,'testGPU',model='sonic_v1_1')

    def test_low_latency_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'selection.json'
            for model in variants.VARIANTS:
                variants.save_selection(model,path)
                self.assertEqual(variants.load_selection(path),model)
                args=controller_args(Path('/deploy/onboard'),'eth0',model=model)
                for name in ('model_encoder.onnx','model_decoder.onnx','observation_config.yaml'):
                    self.assertIn(variants.variant(model)['directory']+'/'+name,args)
                self.assertIn('--zmq-robot-lowcmd-udp-port',args)
        a=variants.model_artifacts('sonic_v1_1');b=variants.model_artifacts('low_latency')
        for name in a['sha256']:
            self.assertNotEqual(a['sha256'][name],b['sha256'][name])
        b['sha256']['model_decoder.onnx']='mutated'
        self.assertNotEqual(variants.model_artifacts('low_latency')['sha256']['model_decoder.onnx'],'mutated')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'policy/low_latency';folder.mkdir(parents=True)
            for name in ('model_encoder.onnx','model_decoder.onnx','observation_config.yaml',
                         'encoder_model_encoder.trt','policy_model_decoder.trt'):
                (folder/name).touch()
            (folder/'qualification.json').write_text(json.dumps(dict(model='sonic_v1_1',passed=True)))
            self.assertFalse(variants.installed(root,'low_latency'))

    def gateway(self):
        return NativeLifecycle([0.]*29, lambda:self.fail('Must not launch'), lambda:'', lambda:None)

    def packet(self, gateway):
        return dict(action='select_sonic_model', model='sonic_v1_1', client='test',
                    seq=1, epoch=gateway.epoch, ticket=gateway.ticket())

    def test_idle_selection_needs_no_feedback_and_invalidates_old_tickets(self):
        g=self.gateway(); packet=self.packet(g); old_epoch=g.epoch
        with patch.object(g.backend,'select_model') as select:
            g.request('/api/controller',packet)
        select.assert_called_once_with('sonic_v1_1')
        self.assertNotEqual(g.epoch,old_epoch)
        self.assertEqual(g.phase,'stopped')
        with patch.object(g.backend,'select_model') as select:
            with self.assertRaises(ValueError):g.request('/api/controller',packet)
        select.assert_not_called()

    def test_selection_rejected_during_every_control_phase(self):
        for phase in ('loading','preparing','prepared','starting_policy','active','error'):
            g=self.gateway();g.phase=phase
            with patch.object(g.backend,'select_model') as select:
                with self.assertRaises(ValueError):g.request('/api/controller',self.packet(g))
            select.assert_not_called()

    def test_unavailable_model_leaves_selection_unchanged(self):
        backend=SonicBackend()
        with patch.object(variants,'installed',return_value=False), patch.object(variants,'save_selection') as save:
            with self.assertRaises(ValueError):backend.select_model('sonic_v1_1')
        save.assert_not_called()
        self.assertFalse(hasattr(backend,'selected_model'))
