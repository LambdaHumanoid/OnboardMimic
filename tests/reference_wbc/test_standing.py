"""Policy standing permits load-induced target error without bypassing health gates."""
import unittest
from unittest.mock import Mock

from onboardmimic.backends.anchor1.adapter import AnchorBackend


class StandingTest(unittest.TestCase):
    def test_reentry_ignores_old_exit_but_keeps_new_exit_and_live_input_gate(self):
        for backend in (AnchorBackend(),):
            gateway, _, status = self.fixture()
            gateway.input_mode='pose';gateway.mode_pending=True;gateway.epoch='new-request'
            gateway.pose_reader.snapshot.return_value={'ready':True}
            status.update(requires_reentry=True,mode_request_epoch='old-request')
            self.assertIsNone(backend.mode_failure(gateway,100.01))
            status.update(mode='pose',playing=True,transition_complete=True)
            self.assertFalse(backend.mode_complete(gateway,status))
            status.update(mode_request_epoch='new-request',requires_reentry=False)
            self.assertIsNone(backend.mode_failure(gateway,100.01))
            self.assertTrue(backend.mode_complete(gateway,status))
            status['requires_reentry']=True
            self.assertIn('参考流中断',backend.mode_failure(gateway,100.01))
            status['mode_request_epoch']='old-request'
            gateway.pose_reader.snapshot.return_value={'ready':False}
            self.assertIn('人体追踪断流',backend.mode_failure(gateway,100.01))

    def fixture(self):
        telemetry = dict(q=[.25] * 29, upright=True, max_speed_rad_s=.05)
        status = dict(mode='planner', playing=True, transition_complete=True,
                      reference_qpos=[0.] * 36, q_target=[0.] * 29)
        gateway = Mock(baseline=[0.] * 29, policy_feedback=(100., status),
                       input_mode='planner', mode_pending=False, still_since=99.)
        gateway.telemetry.return_value = telemetry
        gateway.feedback_ready.return_value = True
        gateway.feedback_safe.return_value = True
        return gateway, telemetry, status

    def test_stable_loaded_stance_does_not_require_target_tracking(self):
        for backend in (AnchorBackend(),):
            gateway, _, _ = self.fixture()
            self.assertTrue(backend.initial_mode_ready(gateway, 100.01))

    def test_invalid_or_unstable_stance_still_blocks_readiness(self):
        changes = (
            lambda g, t, s: t.update(upright=False),
            lambda g, t, s: t.update(max_speed_rad_s=.7),
            lambda g, t, s: t.update(q=[float('nan')] * 29),
            lambda g, t, s: setattr(g, 'policy_feedback', (99., s)),
            lambda g, t, s: setattr(g.feedback_ready, 'return_value', False),
            lambda g, t, s: setattr(g.feedback_safe, 'return_value', False),
            lambda g, t, s: s.update(transition_complete=False),
            lambda g, t, s: s.update(playing=False),
            lambda g, t, s: s.update(mode='pose'),
            lambda g, t, s: s.update(reference_qpos=[.2] * 36),
            lambda g, t, s: s.update(q_target=[float('inf')] * 29),
        )
        for backend in (AnchorBackend(),):
            for index, change in enumerate(changes):
                with self.subTest(backend=backend.id, condition=index):
                    gateway, telemetry, status = self.fixture()
                    change(gateway, telemetry, status)
                    self.assertFalse(backend.initial_mode_ready(gateway, 100.01))

    def test_push_recovery_continues_but_is_not_ready_for_mode_change(self):
        for backend in (AnchorBackend(),):
            gateway, telemetry, _ = self.fixture()
            for speed in (.6, .770207345, 2.):
                with self.subTest(backend=backend.id, speed=speed):
                    telemetry['max_speed_rad_s'] = speed
                    self.assertFalse(backend.initial_mode_ready(gateway, 100.01))
                    self.assertIsNone(backend.mode_failure(gateway, 100.01))
                    backend.command_tick(gateway, telemetry, 100.01)
                    self.assertIsNone(gateway.still_since)
                    self.assertEqual(gateway.last_packet, dict(mode='planner'))
            telemetry['max_speed_rad_s'] = .05
            self.assertTrue(backend.initial_mode_ready(gateway, 100.02))
            backend.command_tick(gateway, telemetry, 100.02)
            self.assertEqual(gateway.still_since, 100.02)

    def test_runtime_health_failures_keep_specific_stop_reasons(self):
        cases = (
            (lambda g, t, s: setattr(g, 'policy_feedback', None), '反馈缺失'),
            (lambda g, t, s: setattr(g, 'policy_feedback', (99., s)), '1010.0 ms'),
            (lambda g, t, s: s.update(playing=False), 'playing=False'),
            (lambda g, t, s: s.update(transition_complete=False), 'transition_complete=False'),
            (lambda g, t, s: s.update(mode='pose'), 'mode=pose'),
            (lambda g, t, s: t.update(upright=False), '身体倾斜'),
            (lambda g, t, s: setattr(g.feedback_ready, 'return_value', False), '未就绪'),
            (lambda g, t, s: setattr(g.feedback_safe, 'return_value', False), '安全检查'),
            (lambda g, t, s: t.update(q=[float('nan')] * 29), '数据无效'),
            (lambda g, t, s: s.update(reference_qpos=[.2] * 36), '参考误差 0.2000'),
        )
        for backend in (AnchorBackend(),):
            for change, reason in cases:
                with self.subTest(backend=backend.id, reason=reason):
                    gateway, telemetry, status = self.fixture()
                    change(gateway, telemetry, status)
                    self.assertIn(reason, backend.mode_failure(gateway, 100.01))

    def test_actual_overspeed_and_fault_checks_remain_enabled(self):
        from onboardmimic.robots.unitree_g1.adapter import G1Adapter
        for backend in (AnchorBackend(),):
            telemetry = dict(fresh=True, valid=True, faults=[], max_speed_rad_s=.77)
            self.assertTrue(backend.feedback_safe(G1Adapter(), telemetry))
            telemetry['max_speed_rad_s'] = 15.01
            self.assertFalse(backend.feedback_safe(G1Adapter(), telemetry))
            telemetry.update(max_speed_rad_s=.77, faults=[3])
            self.assertFalse(backend.feedback_safe(G1Adapter(), telemetry))
