import unittest
from unittest.mock import Mock, patch
import numpy as np
from onboardmimic.backends.anchor1.pipeline import Pipeline, gains
from onboardmimic.backends.anchor1.resources import parameters, require_physical
from onboardmimic.core.registry import select, lab_support


def packet(stamp=1):
    q=np.zeros((5,5,4));q[:,:,0]=1
    return dict(schema='om.anchor.sparse.v1',calibrated=True,positions=np.zeros((5,5,3)).tolist(),
                orientations=q.tolist(),source_timestamp_ns=stamp,source_age_ms=0.)


class AnchorTests(unittest.TestCase):
    def test_launch_uses_admitted_manifest_without_hashing_models_under_lock(self):
        from onboardmimic.backends.anchor1 import resources
        robot, backend = select(backend='anchor1')
        backend.channel_key = 'test'
        with patch.object(resources, 'config', return_value={'python':'/test/python'}) as config, \
                patch.object(resources, 'require_physical', return_value={'python':'/test/python'}) as verify:
            with self.assertRaises(ValueError):
                backend.launch_spec(robot)
            self.assertEqual(backend.physical_prepare_block(), '')
            spec = backend.launch_spec(robot)
            self.assertEqual(spec.argv[:3], ['/test/python','-m','onboardmimic.backends.anchor1.runner'])
            verify.assert_called_once_with(return_config=True)
            config.return_value = {'python':'/changed/python'}
            with self.assertRaises(ValueError):
                backend.launch_spec(robot)
            verify.side_effect = ValueError('failed')
            self.assertTrue(backend.physical_prepare_block())
            config.return_value = {'python':'/test/python'}
            with self.assertRaises(ValueError):
                backend.launch_spec(robot)

    def test_failed_install_check_preserves_previous_config(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        import subprocess
        from scripts import check_anchor1
        old = dict(python='/example/venv/bin/python', supervised_session='old.json')
        with TemporaryDirectory() as directory:
            path = Path(directory)/'config.json'
            path.write_text(json.dumps(old))
            def fail(args, **kwargs):
                candidate = Path(kwargs['env']['OM_ANCHOR_CONFIG'])
                self.assertEqual(json.loads(candidate.read_text()), dict(python=old['python']))
                raise subprocess.CalledProcessError(1, args)
            with patch.object(check_anchor1.subprocess, 'check_output', side_effect=fail):
                with self.assertRaises(subprocess.CalledProcessError):
                    check_anchor1.check(path, old)
            self.assertEqual(json.loads(path.read_text()), old)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_anchor_measured_speed_trip(self):
        robot, backend = select(backend='anchor1')
        self.assertEqual(backend.joint_speed_limit_rad_s, 15.)
        t = dict(valid=True, fresh=True, faults=[], max_speed_rad_s=15.)
        self.assertTrue(backend.feedback_safe(robot, t))
        self.assertFalse(backend.feedback_safe(robot, dict(t, max_speed_rad_s=15.001)))
        self.assertFalse(backend.feedback_safe(robot, dict(t, faults=[1])))
        self.assertFalse(backend.feedback_safe(robot, dict(t, fresh=False)))
        self.assertFalse(robot.safe(t))

    def test_installation_checks_persist_without_operator_or_expiry(self):
        from onboardmimic.backends.anchor1 import resources as r
        cfg = dict(files={})
        identity = r.identity(cfg, 'model')
        timing = dict(passed=True, synthetic=True, physical_motion=False,
                      ticks=150, deadline_exceedances=0, latency_ms=dict(maximum=19))
        probe = dict(model='anchor1', physical_output=False, passed=True, failure='',
                     diagnostic=dict(error='OM control channel timeout'),
                     stages=[['planner', True, False], ['pose', True, False],
                             ['operator_return', True, True], ['planner', True, True],
                             ['skydive', True, False], ['page_action', True, False]])
        report = dict(identity, timing=timing, probe=probe)
        _, backend = select(backend='anchor1')
        with patch.object(r, 'config', return_value=cfg), patch.object(r, 'validate', return_value='model'):
            with self.assertRaises(ValueError):
                require_physical()
            cfg['installation_checks'] = report
            with patch('time.time', return_value=4_000_000_000):
                self.assertEqual(backend.physical_prepare_block(), '')
                self.assertFalse(backend.prepare_time_block())
                self.assertEqual(require_physical(), report)
            for change in [dict(model_sha256='changed'), dict(implementation_sha256='changed'),
                           dict(installation_sha256='changed'), dict(probe=dict(probe, passed=False)),
                           dict(probe=dict(probe, stages=probe['stages'][:-1])),
                           dict(timing=dict(timing, deadline_exceedances=1))]:
                cfg['installation_checks'] = dict(report, **change)
                with self.assertRaises(ValueError):
                    require_physical()

    def test_invalid_installation_blocks_before_bridge_reset(self):
        from onboardmimic.core.lifecycle import Lifecycle
        robot, backend = select(backend='anchor1')
        guard, launch = Mock(), Mock()
        with patch('onboardmimic.backends.anchor1.resources.config', return_value={}) as config:
            g = Lifecycle(backend.baseline(robot), launch, lambda: '', guard,
                          physical=True, robot=robot, backend=backend)
            self.assertFalse(g.status()['prepare_available'])
            self.assertIn('安装自检未通过', g.status()['prepare_block_reason'])
            config.assert_called_once()
        g.feedback_ready = Mock(return_value=True)
        g.protection_executor = Mock()
        with self.assertRaisesRegex(ValueError, '安装自检未通过'):
            g.request('/api/controller', dict(client='fixture', seq=1, epoch=g.epoch,
                      ticket=g.ticket(), action='prepare_pose', confirm_experimental_protection=True))
        guard.assert_not_called()
        launch.assert_not_called()
        g.protection_executor.reset.assert_not_called()
        self.assertEqual(g.phase, 'stopped')

    def make(self):
        policy=Mock();policy.step.return_value=dict(q_target=parameters()['default_angles'],tick=0)
        return Pipeline(policy=policy, fk=lambda state:(np.zeros((5,3)),np.tile([1.,0,0,0],(5,1)))), policy

    def test_registration_keeps_protection_and_lab_boundary(self):
        robot,backend=select(backend='anchor1')
        self.assertEqual(len(backend.baseline(robot)),29)
        self.assertTrue(backend.requires_protected_output)
        self.assertEqual(backend.mode_spec('planner').role,'standing')
        self.assertEqual(backend.mode_spec('pose').fallback,'planner')
        self.assertIn('anchor1',[b['id'] for b in lab_support(robot.id)])
        with patch.dict('os.environ',{},clear=True),self.assertRaises(ValueError):backend.launch_spec(robot)

    def test_standing_without_pose_and_dedicated_gains(self):
        pipeline, policy=self.make()
        result,status=pipeline.step({'quaternion':[1.,0,0,0]},1.)
        self.assertTrue(policy.step.call_args.args[-1])
        self.assertEqual(status['mode'],'planner')
        np.testing.assert_allclose(gains(pipeline.cfg)[0],parameters()['kp'])
        self.assertFalse(np.array_equal(gains(pipeline.cfg)[0],[100]*29))
        pipeline.close();policy.close.assert_called_once()

    def test_pose_loss_returns_standing_and_reconnect_requires_request(self):
        pipeline,policy=self.make();pipeline.ingest(packet(),1.);pipeline.enter_pose(1.)
        _,s=pipeline.step({'quaternion':[1.,0,0,0]},1.1);self.assertEqual(s['mode'],'pose')
        pipeline.ingest(packet(),1.19)  # duplicate cannot renew TTL
        _,s=pipeline.step({'quaternion':[1.,0,0,0]},1.21);self.assertEqual(s['mode'],'planner');self.assertTrue(s['requires_reentry'])
        pipeline.ingest(packet(2),1.22)
        _,s=pipeline.step({'quaternion':[1.,0,0,0]},1.23);self.assertEqual(s['mode'],'planner')
        pipeline.enter_pose(1.24);_,s=pipeline.step({'quaternion':[1.,0,0,0]},1.25);self.assertEqual(s['mode'],'pose')

    def test_invalid_input_never_reaches_policy(self):
        pipeline,policy=self.make()
        for mutate in (lambda p:p.update(calibrated=False),lambda p:p.update(source_age_ms=201),
                       lambda p:p.update(source_timestamp_ns=0),lambda p:p.update(positions=[])):
            p=packet();mutate(p)
            with self.assertRaises(ValueError):pipeline.ingest(p,1.)
        policy.step.assert_not_called()
        with self.assertRaises(ValueError):pipeline.enter_pose(1.)
        pipeline.ingest(packet(20),1.)
        with self.assertRaises(ValueError):pipeline.ingest(packet(19),1.01)

    def test_runtime_deadline_does_not_inherit_offline_test_budget(self):
        from onboardmimic.backends.anchor1.policy import Policy
        import inspect
        self.assertEqual(inspect.signature(Policy).parameters['response_timeout'].default,.04)
        policy=Policy.__new__(Policy)
        policy.pending=b'';policy.tick=12;policy.selector=Mock();policy.selector.select.return_value=[]
        policy.process=Mock();policy.process.poll.return_value=None
        with self.assertRaisesRegex(TimeoutError,'tick=12.*limit_ms=40.0'):
            policy.read(.04)

    def test_output_uses_existing_protected_packet_format(self):
        from onboardmimic.robots.unitree_g1.bridge.command_packet import encode
        from onboardmimic.robots.unitree_g1.bridge.lowcmd_transport import LowCmdUdpPacket
        params=parameters()
        payload=encode(params['default_angles'],params['kp'],params['kd'],
                       stream=12,sequence=1,timestamp_ns=100,mode_machine=5)
        self.assertTrue(payload)
        with self.assertRaises(ValueError):
            encode([float('nan')]*29,params['kp'],params['kd'],stream=12,sequence=2,timestamp_ns=101,mode_machine=5)
