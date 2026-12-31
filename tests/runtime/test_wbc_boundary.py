"""Alternate WBC contract tests use no sockets, model engine or robot SDK."""
import unittest
from unittest.mock import Mock
from tests.test_adapters import TwoJointRobot, OtherBackend
from onboardmimic.core.contracts import WBCBackend, S0Backend
from onboardmimic.core.lifecycle import Lifecycle
from onboardmimic.backends.sonic.adapter import SonicBackend


class RecordingBackend(OtherBackend):
    def recording_status(self, gateway, context):
        self.context = context
        return dict(record_ready=True, contract_sha256='test-contract', session_id='test-run', reason='')

    def model_status(self):
        return dict(selected='a', options=[dict(id='a'), dict(id='b')])

    def select_model(self, value):
        self.selected = value


class WBCBoundaryTest(unittest.TestCase):
    def test_calibration_permits_running_standing_but_rejects_pose_and_transition(self):
        runtime, backend, _ = self.make_runtime()
        runtime.validate = Mock()
        runtime.status = Mock(return_value={})
        backend.calibrate_input = Mock()
        for phase in ('stopped', 'prepared', 'active'):
            with self.subTest(phase=phase):
                runtime.phase = phase
                runtime.input_mode = 'pose'
                with self.assertRaisesRegex(ValueError, 'Return to standing'):
                    runtime.request('/api/controller', dict(action='calibrate_input'))
                runtime.input_mode = backend.initial_mode
                runtime.mode_pending = True
                with self.assertRaisesRegex(ValueError, 'Return to standing'):
                    runtime.request('/api/controller', dict(action='calibrate_input'))
                runtime.mode_pending = False
        backend.calibrate_input.assert_not_called()
        for phase in ('stopped', 'prepared', 'active'):
            runtime.phase = phase
            runtime.request('/api/controller', dict(action='calibrate_input'))
        self.assertEqual(backend.calibrate_input.call_count, 3)
        for phase in ('loading', 'preparing', 'starting_policy', 'error'):
            runtime.phase = phase
            with self.assertRaisesRegex(ValueError, 'Wait until the controller'):
                runtime.request('/api/controller', dict(action='calibrate_input'))

    def test_calibration_availability_depends_on_mode_not_process(self):
        runtime, backend, _ = self.make_runtime()
        backend.supports_input_calibration = True
        self.assertTrue(runtime.status()['input_calibration_available'])
        runtime.phase = 'stopped'
        self.assertTrue(runtime.status()['input_calibration_available'])
        runtime.process = None
        self.assertTrue(runtime.status()['input_calibration_available'])
        runtime.mode_pending = True
        self.assertFalse(runtime.status()['input_calibration_available'])
        runtime.mode_pending = False
        runtime.input_mode = 'pose'
        self.assertFalse(runtime.status()['input_calibration_available'])

    def test_lab_capabilities_are_distinct_from_readiness(self):
        from onboardmimic.core.registry import lab_support, select
        self.assertEqual([item['id'] for item in lab_support('unitree_g1')], ['anchor1','sonic'])
        for name in ('supermimic', 'wbt-supermimic'):
            with self.assertRaises(ValueError):
                select('unitree_g1', name)
        for name in ('anchor1',):
            robot, backend = select('unitree_g1', name)
            runtime = Lifecycle(backend.baseline(robot), Mock(), lambda: '', robot.guard,
                                robot=robot, backend=backend)
            lab = runtime.status()['lab']
            self.assertTrue(lab['recording_supported'])
            self.assertTrue(lab['replay_supported'])
            self.assertFalse(lab['record_ready'])
            self.assertEqual(lab['backend_label'], backend.label)
            self.assertEqual([item['id'] for item in lab['supported_wbcs']], ['anchor1','sonic'])

    def make_runtime(self):
        backend, robot = RecordingBackend(), TwoJointRobot()
        clock = [100.]
        process = Mock(pid=123)
        process.poll.return_value = None
        runtime = Lifecycle(backend.baseline(robot), lambda: process,
            lambda: '', robot.guard, robot=robot, backend=backend, clock=lambda: clock[0])
        runtime.ingest('fixture/state', [.1, -.1])
        runtime.phase = 'active'
        runtime.process = process
        return runtime, backend, clock

    def test_adapter_compatibility_and_unsupported_features_fail_closed(self):
        self.assertIs(S0Backend, WBCBackend)
        backend = OtherBackend()
        self.assertFalse(backend.supports_reference_replay)
        for fn, arg in ((backend.validate_replay_environment, {}),
                        (backend.replay_launch_environment, '/tmp/test')):
            with self.assertRaises(ValueError): fn(arg)
        self.assertFalse(backend.recording_status(None, {})['record_ready'])

    def test_software_recording_cannot_bypass_common_feedback_gate(self):
        runtime, backend, clock = self.make_runtime()
        self.assertTrue(runtime.status()['lab']['record_ready'])
        self.assertEqual(backend.context['pid'], 123)
        clock[0] += .3
        self.assertFalse(runtime.status()['lab']['record_ready'])
        runtime.tick()
        self.assertEqual(runtime.phase, 'error')
        runtime.process.kill.assert_called_once()
        self.assertIsNotNone(runtime.stop_diagnostic)
        runtime.ingest('fixture/state', [.1, -.1])
        self.assertFalse(runtime.status()['lab']['record_ready'])

    def test_version_status_and_selection_are_not_sonic_specific(self):
        runtime, backend, clock = self.make_runtime()
        status = runtime.status()
        self.assertEqual(status['wbc_version']['selected'], 'a')
        self.assertIsNone(status['sonic_model'])
        def request(action, seq):
            return runtime.request('/api/controller', dict(action=action, model='b',
                client='fixture', seq=seq, epoch=runtime.epoch, ticket=runtime.ticket()))
        with self.assertRaises(ValueError): request('select_wbc_version', 1)
        self.assertFalse(hasattr(backend, 'selected'))
        runtime.phase = 'stopped'
        runtime.process = None
        with self.assertRaises(ValueError): request('select_sonic_model', 2)
        request('select_wbc_version', 3)
        self.assertEqual(backend.selected, 'b')

    def test_sonic_replay_configuration_is_adapter_owned(self):
        backend = SonicBackend()
        self.assertTrue(backend.supports_reference_replay)
        with self.assertRaises(ValueError): backend.validate_replay_environment({})
        backend.validate_replay_environment(dict(OM_SONIC_NATIVE_RECEIVER='1', OM_SONIC_NATIVE_TELEMETRY_PORT='1234'))
        self.assertEqual(backend.replay_launch_environment('/test/control.sock'),
                         {'OM_SONIC_REPLAY_SOCKET': '/test/control.sock'})


from onboardmimic.core.standing_pose import StandingPoseBackend


class PoseOnlyBackend(StandingPoseBackend, OtherBackend):
    standing_position_tolerance_rad = .1
    input_ready = False

    def standing_reference(self, gateway):
        return dict(standing_target=list(gateway.baseline))

    def pose_input_ready(self, gateway):
        return self.input_ready



class ModeContractTest(unittest.TestCase):
    def make_runtime(self, backend):
        from onboardmimic.core.registry import _validate_pair
        robot = TwoJointRobot()
        _validate_pair(robot, backend)
        self.now = 100.
        self.log = ''
        self.seq = 0
        self.process = Mock(pid=123)
        self.process.poll.return_value = None
        self.g = Lifecycle(backend.baseline(robot), lambda: self.process,
            lambda: self.log, robot.guard, robot=robot, backend=backend, clock=lambda: self.now)
        self.g.ingest('fixture/state', [.1, -.1])
        return self.g

    def request(self, action, **fields):
        self.seq += 1
        return self.g.request('/api/controller', dict(action=action, client='test',
            seq=self.seq, epoch=self.g.epoch, ticket=self.g.ticket(), **fields))

    def activate(self):
        self.request('prepare_pose')
        self.log = 'fixture-ready'
        self.g.tick()
        self.request('start_policy')
        self.log = 'fixture-running'
        self.g.tick()
        self.assertEqual(self.g.phase, 'active')

    def confirm_standing(self):
        self.g.ingest('fixture/state', [.1, -.1])
        self.g.policy_feedback = (self.now, dict(mode='planner', playing=True))

    def test_pose_only_starts_standing_without_tracking(self):
        backend = PoseOnlyBackend()
        g = self.make_runtime(backend)
        self.confirm_standing()
        self.activate()
        self.assertEqual(g.input_mode, 'planner')
        self.assertNotIn('planner', backend.capabilities)
        self.assertEqual(g.last_packet, {'standing_target': [.1, -.1]})
        self.assertFalse(g.status()['planner_control_allowed'])
        self.now += .6
        self.confirm_standing()
        g.tick()
        with self.assertRaisesRegex(ValueError, '人体追踪'): self.request('select_pose')
        backend.input_ready = True
        self.assertTrue(g.status()['pose_input_ready'])
        self.request('select_pose')
        self.assertTrue(g.mode_pending)
        self.now += .2
        g.ingest('fixture/state', [.1, -.1])
        g.policy_feedback = (self.now, dict(mode='pose', playing=True, transition_complete=True))
        g.tick()
        self.assertFalse(g.mode_pending)
        backend.input_ready = False
        g.tick()
        self.assertEqual(g.input_mode, 'planner')
        self.assertTrue(g.mode_pending)
        self.process.kill.assert_not_called()
        self.now += .2
        self.confirm_standing()
        g.tick()
        self.assertFalse(g.mode_pending)
        self.assertEqual(g.phase, 'active')

    def test_standing_rejects_walking_and_pose_stop_returns_to_standing(self):
        backend = PoseOnlyBackend()
        g = self.make_runtime(backend)
        self.confirm_standing()
        self.activate()
        self.seq += 1
        with self.assertRaises(ValueError):
            g.request('/api/control', dict(client='test', seq=self.seq, epoch=g.epoch,
                                          ticket=g.ticket(), move='forward'))
        g.input_mode = 'pose'
        backend.input_ready = True
        self.seq += 1
        g.request('/api/control', dict(client='test', seq=self.seq, epoch=g.epoch,
                                      ticket=g.ticket(), stop=True))
        self.assertEqual(g.input_mode, 'planner')
        self.assertTrue(g.mode_pending)
        self.now += .2
        self.confirm_standing()
        g.tick()
        self.assertEqual(g.input_mode, 'planner')
        self.assertFalse(g.mode_pending)
        self.process.kill.assert_not_called()

    def test_missing_startup_standing_confirmation_times_out(self):
        g = self.make_runtime(PoseOnlyBackend())
        self.request('prepare_pose')
        self.log = 'fixture-ready'
        g.tick()
        self.request('start_policy')
        self.log = 'fixture-running'
        self.now += g.backend.handoff_timeout + .1
        g.ingest('fixture/state', [.1, -.1])
        g.tick()
        self.assertEqual(g.phase, 'error')
        self.process.kill.assert_called_once()

    def test_standing_requires_real_confirmation_before_start(self):
        g = self.make_runtime(PoseOnlyBackend())
        self.request('prepare_pose')
        self.log = 'fixture-ready'
        g.tick()
        self.request('start_policy')
        self.log = 'fixture-running'
        g.tick()
        self.assertEqual(g.phase, 'starting_policy')
        self.confirm_standing()
        g.tick()
        self.assertEqual(g.phase, 'active')
        self.now += .3
        g.ingest('fixture/state', [.1, -.1])
        g.tick()
        self.assertEqual(g.phase, 'error')
        self.process.kill.assert_called_once()

    def test_same_planner_name_does_not_generate_sonic_packets(self):
        g = self.make_runtime(OtherBackend())
        self.activate()
        self.assertEqual(set(g.last_packet), {'speed'})
        self.assertNotIn('movement_direction', g.last_packet)

    def test_custom_modes_need_fresh_ack_and_use_declared_fallback(self):
        from onboardmimic.core.contracts import InputMode
        class CustomBackend(OtherBackend):
            modes = (InputMode('hold', 'Hold', stop_action='hold'),
                     InputMode('track', 'Tracking', timeout_s=.4, fallback='hold', stop_action='fallback'))
            initial_mode = 'hold'
        g = self.make_runtime(CustomBackend())
        self.activate()
        self.request('select_input_mode', input_mode='track')
        self.assertTrue(g.mode_pending)
        g.policy_feedback = (self.now, dict(mode='track', playing=True))
        g.tick_mode(self.now)
        self.assertTrue(g.mode_pending)
        self.now += .2
        g.policy_feedback = (self.now, dict(mode='track', playing=True))
        g.tick_mode(self.now)
        self.assertFalse(g.mode_pending)
        g.begin_mode('track')
        self.now += .5
        g.tick_mode(self.now)
        self.assertEqual(g.input_mode, 'hold')
        self.assertTrue(g.mode_pending)
        self.now += 2.1
        g.tick_mode(self.now)
        self.assertEqual(g.phase, 'error')
        self.process.kill.assert_called_once()

    def test_invalid_and_cyclic_modes_rejected_before_io(self):
        from onboardmimic.core.contracts import InputMode
        from onboardmimic.core.registry import _validate_pair
        backend = PoseOnlyBackend()
        for modes in ((), (InputMode('pose', 'Pose', fallback='missing'),),
                      (InputMode('pose', 'Pose', fallback='other'), InputMode('other', 'Other', fallback='pose'))):
            backend.modes = modes
            with self.assertRaises(ValueError): _validate_pair(TwoJointRobot(), backend)
