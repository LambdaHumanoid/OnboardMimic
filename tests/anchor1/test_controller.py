import unittest
from unittest.mock import Mock, patch
from onboardmimic.backends.anchor1.controller import ButtonEdge, mode_button
from onboardmimic.backends.anchor1.reference import Reference
from onboardmimic.core.lifecycle import Lifecycle
from onboardmimic.core.registry import select


class ShortcutTest(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        clock = patch("onboardmimic.backends.anchor1.reference.time.monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        robot, self.b = select(backend='anchor1')
        self.start = Mock()
        g = self.g = Lifecycle(self.b.baseline(robot), self.start, lambda: '', Mock(),
                               robot=robot, backend=self.b, clock=lambda: self.now)
        g.pose_reader = Reference('unused')
        g.pose_reader.at = self.now
        g.pose_reader.packet = dict(schema='om.anchor.sparse.v1', calibrated=True,
                                    positions=[0]*5, source_age_ms=1)
        g.feedback_ready = Mock(return_value=True)
        g.telemetry = Mock(return_value=dict(fresh=True, valid=True, faults=[], upright=True,
                                           max_speed_rad_s=.1, q=g.baseline))
        self.b.standing_confirmed = Mock(return_value=True)

    def test_planner_speed_when_omitted(self):
        self.b.capabilities = self.b.capabilities | {'planner'}
        self.g.input_mode = 'planner'
        self.b.accept_command(self.g, dict(client='test', seq=1, move='forward'), self.now)
        self.assertEqual(self.g.lease.speed, .3)

    def enable(self, enabled=True):
        g = self.g
        return g.request('/api/controller', dict(action='mode_shortcut', enabled=enabled,
            client='web', seq=len(g.sequence)+1, **g.control_ticket()))

    def tick(self, pressed, dt=.04):
        self.now += dt
        g = self.g
        g.pose_reader.at = self.now
        g.pose_reader.packet['button'] = dict(primary=pressed, stamp=int(self.now*1e9),
                                              session='one', valid_until=self.now+.1)
        self.b.command_tick(g, g.telemetry(), self.now)

    def activate(self):
        self.g.phase = 'active'
        self.g.alive = Mock(return_value=True)
        self.g.still_since = self.now-1

    def test_toggle_and_hold(self):
        self.assertTrue(self.g.status()['mode_shortcut']['enabled'])
        self.tick(False)
        self.tick(True)
        self.start.assert_not_called()
        self.activate()
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.tick(False)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'pose')
        self.assertTrue(self.g.mode_pending)
        self.tick(False)
        self.tick(True)
        self.g.mode_pending = False
        self.tick(True, .6)
        self.assertEqual(self.g.input_mode, 'pose')
        self.tick(False)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.assertNotIn('button', self.g.pose_reader.snapshot()['reference'])

    def test_enabling_does_not_switch_while_held(self):
        # This harness drives command_tick manually without a live controller process.
        self.g.tick = Mock()
        self.g.process = Mock(pid=1234)
        self.activate()
        self.assertFalse(self.enable(False)['mode_shortcut']['enabled'])
        self.tick(False)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.assertTrue(self.enable()['mode_shortcut']['enabled'])
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.tick(False)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'pose')

    def test_not_ready_or_busy(self):
        self.activate()
        self.b.configure_shortcut(False)
        self.tick(False)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.b.configure_shortcut(True)
        self.g.still_since = None
        self.tick(False)
        self.tick(True)
        self.assertIn('站稳', self.g.mode_error)
        self.g.pose_reader.packet['calibrated'] = False
        self.tick(False, .6)
        self.tick(True)
        self.assertIn('追踪', self.g.mode_error)
        self.g.pose_reader.packet['calibrated'] = True
        self.g.lease.owner = 'other'
        self.tick(False, .6)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')
        self.g.lease.owner = None
        self.g.feedback_ready.return_value = False
        self.tick(False, .6)
        self.tick(True)
        self.assertEqual(self.g.input_mode, 'planner')

    def test_only_left_x_toggles_mode(self):
        edge = ButtonEdge()
        def tick(i, left, right):
            now = 10**9 + i * 10**7
            streams = {side + '_controller': dict(fresh=True, source_timestamp_ns=i+1,
                       age_ms=0, payload=dict(primary=pressed))
                       for side, pressed in [('left', left), ('right', right)]}
            data = dict(data_source='sdk', receiver_running=True, receiver_session='one',
                        updated_monotonic_ns=now, streams=streams)
            return edge.update(mode_button(data, now), 'e', now/1e9)
        self.assertFalse(tick(0, False, False))
        self.assertFalse(tick(1, False, True))
        self.assertTrue(tick(2, True, False))
        self.assertFalse(tick(3, True, False))

    def test_button_clock(self):
        stream = dict(fresh=True, source_timestamp_ns=12, age_ms=12, payload=dict(primary=False))
        data = dict(data_source='sdk', receiver_running=True, receiver_session='one',
                    updated_monotonic_ns=10**9, streams=dict(right_controller=dict(stream, payload=dict(primary=True))))
        self.assertIsNone(mode_button(data, 10**9))
        data['streams']['left_controller'] = stream
        self.assertIsNone(mode_button(data, 1190000000))
        s = mode_button(data, 10**9)
        edge = ButtonEdge()
        self.assertFalse(edge.update(s,'e',1.))
        self.assertFalse(edge.update(dict(s,primary=True),'e',1.01))
        self.assertFalse(edge.update(dict(s,primary=True,stamp=13,session='new'),'e',1.02))
        self.assertFalse(edge.update(dict(s,stamp=14),'e',1.03))
        self.assertFalse(edge.update(dict(s,stamp=15,primary=True),'e',1.21))
        self.assertFalse(edge.update(dict(s,stamp=16,primary=True,valid_until=1.5),'e',1.31))
