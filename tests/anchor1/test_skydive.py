import asyncio
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from onboardmimic.backends.anchor1 import end_effector, skydive, revo2
from onboardmimic.backends.anchor1.page_motion import PageMotion
from onboardmimic.console.skydive import camera, project
from onboardmimic.robots.unitree_g1.telemetry import feedback
from onboardmimic.core.lifecycle import Lifecycle
from onboardmimic.core.registry import select
from onboardmimic.core.runtime import monitor_runtime


class SkyTest(unittest.TestCase):
    def setUp(self):
        robot, backend = select(backend='anchor1')
        self.now = 5.
        g = self.g = Lifecycle(backend.baseline(robot), Mock(), lambda:'', robot.guard,
                               robot=robot, backend=backend, clock=lambda:self.now,require_continuity=False)
        g.phase = 'active'
        g.process = Mock(pid=52)
        g.process.poll.return_value = None
        g.still_since = self.now-1
        g.robot.telemetry = Mock(return_value=dict(fresh=True, valid=True, faults=[], upright=True, tilt_deg=0.,
                                                   max_speed_rad_s=.1, q=g.baseline))
        g.policy_feedback = (self.now, dict(mode='planner',playing=True,transition_complete=True,
            reference_qpos=[0]*7+g.baseline, q_target=g.baseline))
        self.seq = 0

    def send(self, action, **extra):
        self.seq += 1
        return self.g.request('/api/controller', dict(action=action,client='ui',seq=self.seq,
                                                       **self.g.control_ticket(),**extra))

    def ack(self, index):
        g = self.g
        self.now += .02
        g.policy_feedback = (self.now,dict(mode='skydive',mode_request_epoch=g.epoch,
            playing=True,transition_complete=True,page_index=index))
        g.tick()

    def enter(self):
        result = self.send('select_input_mode',input_mode='skydive')
        self.assertFalse(result['skydive']['ready'])
        self.now += .5
        self.ack(0)
        s = self.g.status()['skydive']
        self.assertTrue(s['ready'])
        return s['revision']

    def test_revision_receipt_and_return(self):
        first = self.enter()
        cmd = self.send('page_action',operation='walk_forward',revision=first)['skydive']
        self.assertTrue(cmd['busy'])
        with self.assertRaises(ValueError):
            self.send('page_action',operation='hold',revision=cmd['revision'])
        self.ack(1)
        self.assertTrue(skydive.status(self.g)['ready'])
        with self.assertRaises(ValueError):
            self.send('page_action',operation='walk_forward',revision=first)
        with self.assertRaises(ValueError):
            self.send('page_action',operation='right_grasp',revision=cmd['revision'])
        self.send('select_input_mode',input_mode='planner')
        self.assertIsNone(self.g.page_command)

    def test_only_saturated_wrist_direction_is_disabled(self):
        self.enter()
        for i in range(5):
            s = skydive.status(self.g)
            self.send('page_action',operation='left_roll_in',revision=s['revision'])
            self.ack(i+1)
        s = skydive.status(self.g)
        self.assertNotIn('left_roll_in',s['actions'])
        self.assertIn('left_roll_out',s['actions'])
        self.assertIn('right_roll_in',s['actions'])
        self.send('page_action',operation='left_roll_out',revision=s['revision'])
        self.ack(6)
        self.assertIn('left_roll_in',skydive.status(self.g)['actions'])

    def test_hold_requires_new_receipt_current_feedback_and_unexpired_press(self):
        first = self.enter()
        def send(action,rev):
            return self.send('page_action',operation=action,revision=rev)['skydive']
        s = send('stride_forward', first)
        receipt = s['hold_revision']
        self.assertTrue(receipt)
        with self.assertRaises(ValueError):
            send('stride_hold',receipt)
        self.ack(1)
        self.g.policy_feedback[1]['transition_complete'] = False
        s = send('stride_hold',receipt)
        self.assertEqual(s['action_count'],1)
        with self.assertRaises(ValueError):
            send('stride_hold',receipt)
        with self.assertRaises(ValueError):
            send('walk_backward',s['revision'])
        self.now += .21
        self.g.policy_feedback = self.now,self.g.policy_feedback[1]
        with self.assertRaises(ValueError):
            send('stride_hold',s['hold_revision'])
        self.ack(1)
        s = send('stride_backward',s['revision'])
        self.ack(2)
        self.g.policy_feedback[1]['transition_complete'] = False
        self.assertIsNone(send('stride_end',s['revision'])['hold_revision'])
        with self.assertRaises(ValueError):
            send('stride_hold',s['hold_revision'])
        self.send('select_input_mode',input_mode='planner')
        self.assertIsNone(self.g.page_command)

    def test_visible_profiles_and_default(self):
        self.assertEqual(skydive.status(self.g)['profile'], 'medium')
        first = self.enter()
        status = skydive.status(self.g)
        self.assertEqual(status['profile'], 'medium')
        self.assertEqual([a for a in status['actions'] if a.startswith('step_')],
                         ['step_medium','step_large'])
        with self.assertRaises(ValueError):
            self.send('page_action',operation='step_fine',revision=first)
        result = self.send('page_action',operation='step_large',revision=first)
        self.assertEqual(result['skydive']['profile'], 'large')

    def test_motion_evidence_is_tied_to_accepted_revision(self):
        first = self.enter()
        with self.assertLogs('control_audit', level='INFO') as logs:
            cmd = self.send('page_action',operation='walk_left',revision=first)['skydive']
        entry = json.loads(logs.records[-1].getMessage())
        self.assertEqual(entry['operation'], 'walk_left')
        self.assertEqual(entry['profile'], 'medium')
        self.assertEqual(entry['offsets'], [0.]*12)
        self.assertNotIn(first, logs.records[-1].getMessage())
        self.assertIsNone(cmd['motion'])
        self.ack(1)
        evidence = dict(reference_xy_m=[0.,.04], estimated_xy_m=[.004,.035])
        self.g.policy_feedback[1]['page_motion'] = evidence
        self.assertEqual(skydive.status(self.g)['motion'], evidence)
        self.g.policy_feedback[1]['page_index'] = 0
        self.assertIsNone(skydive.status(self.g)['motion'])
        self.g.policy_feedback[1]['page_index'] = 1
        self.now += .2
        self.assertIsNone(skydive.status(self.g)['motion'])

    def tilt(self, degrees, axis=2):
        half = math.radians(degrees) / 2
        quat = [math.cos(half), 0., 0., 0.]
        quat[axis] = math.sin(half)
        body = dict(motor_state=[dict(q=q, dq=0.) for q in self.g.baseline])
        state = feedback({'rt/lowstate': (self.now, body),
                          'rt/secondary_imu': (self.now, dict(quaternion=quat))},
                         self.g.baseline, self.now)
        self.g.robot.telemetry.return_value = state
        return state

    def test_entry_and_standing_keep_original_tilt_limit(self):
        self.assertTrue(self.tilt(20.)['upright'])
        self.assertFalse(self.tilt(21.)['upright'])
        with self.assertRaisesRegex(ValueError, '站稳'):
            self.g.select_mode('skydive', self.g.control_ticket())
        self.assertIn('身体倾斜', self.g.backend.standing_failure(self.g, self.now))
        self.g.tick()
        self.assertEqual(self.g.phase, 'error')

    def test_in_mode_tilt_limit_applies_to_actions_and_fallback(self):
        revision = self.enter()
        g = self.g
        self.assertAlmostEqual(self.tilt(90., axis=3)['tilt_deg'], 0.)
        for angle, axis in ((21., 2), (-35., 1), (44.99, 2)):
            with self.subTest(angle=angle):
                self.assertFalse(self.tilt(angle, axis)['upright'])
                g.tick()
                self.assertEqual(g.input_mode, 'skydive')
                self.assertTrue(skydive.authorized(g))
                self.assertFalse(project(g.status())['task']['robot_stable'])
        self.send('page_action', operation='waist_reset', revision=revision)
        self.ack(1)
        self.tilt(45.)
        self.assertFalse(skydive.authorized(g))
        g.tick()
        self.assertEqual(g.input_mode, 'planner')
        self.assertIn('45.0° / 45°', g.mode_error)
        self.assertEqual(g.mode_incident['action'], 'waist_reset')
        self.assertTrue(g.mode_incident['feedback_ok'])
        self.assertAlmostEqual(g.mode_incident['tilt_deg'], 45.)

    def test_missing_tilt_and_excess_roll_do_not_authorize(self):
        self.enter()
        self.tilt(-46., axis=1)
        self.assertFalse(skydive.authorized(self.g))
        self.g.robot.telemetry.return_value.pop('tilt_deg')
        self.assertFalse(skydive.authorized(self.g))
        self.g.tick()
        self.assertEqual(self.g.input_mode, 'planner')
        self.assertIn('倾角不可用', self.g.mode_error)

    def test_fallback_evidence_logged_once_by_monitor(self):
        self.enter()
        self.tilt(-48., axis=1)
        self.g.tick()
        transport = SimpleNamespace(stop=threading.Event(), last_tick=self.now, thread=Mock())
        with patch('onboardmimic.core.runtime.wait_event', side_effect=[False, False, True]), \
             patch('onboardmimic.core.runtime.time.monotonic', return_value=self.now), \
             patch('onboardmimic.core.runtime.RunningAdmissionObserver'), \
             self.assertLogs('runtime_audit', level='WARNING') as logs:
            monitor_runtime(self.g, transport, Mock())
        self.assertEqual(len(logs.records), 1)
        incident = json.loads(logs.records[0].getMessage())
        self.assertEqual(incident['event'], 'skydive_fallback')
        self.assertAlmostEqual(incident['tilt_deg'], 48.)
        self.assertEqual(incident['limit_deg'], 45.)

    def test_stale_and_unprotected(self):
        self.enter()
        g = self.g
        g.physical = True
        self.assertFalse(skydive.authorized(g))
        g.protection_executor = Mock()
        g.protection_executor.snapshot.return_value = dict(fresh=True,armed=True,wbc_pid=52)
        self.assertTrue(skydive.authorized(g))
        g.protection_executor.snapshot.return_value['fenced'] = True
        self.assertFalse(skydive.authorized(g))
        g.physical = False
        self.now += .2
        g.tick()
        self.assertEqual(g.input_mode,'planner')
        self.assertIn('策略反馈异常', g.mode_error)
        self.assertFalse(g.mode_incident['feedback_ok'])
        self.assertAlmostEqual(g.mode_incident['feedback_age_ms'], 200.)

    def test_step_and_limits(self):
        p = np.zeros((5,3))
        p[3:,2] = -.8
        page = PageMotion({},lambda state:(p,np.tile([1.,0,0,0],(5,1))))
        cmd = skydive.next_command(page.command,'walk_forward')
        samples = [page.sample(cmd)[0][-1] for _ in range(44)]
        self.assertFalse(page.plan)
        self.assertGreater(samples[8][3,2],-.8)
        self.assertAlmostEqual(samples[8][4,2],-.8)
        np.testing.assert_allclose(samples[-1][:,0],.08)
        np.testing.assert_allclose(samples[-1][:,2],p[:,2])
        with self.assertRaises(ValueError):
            for _ in range(20):
                cmd = skydive.next_command(cmd,'right_down')
        with self.assertRaises(ValueError):
            skydive.next_command(skydive.next_command(skydive.initial(),'waist_down'),'turn_left')

    def test_camera(self):
        with TemporaryDirectory() as path, patch.dict(os.environ,OM_RGBD_DIR=path):
            p = Path(path)/'depth.jpg'
            p.write_bytes(b'\xff\xd8sample\xff\xd9')
            self.assertEqual(camera(p.name),p.read_bytes())
            self.assertIsNone(camera('other.jpg'))
            os.utime(p,(1,1))
            self.assertIsNone(camera(p.name))

    def test_independent_wrist_camera(self):
        with TemporaryDirectory() as main, TemporaryDirectory() as wrist, patch.dict(
                os.environ, OM_RGBD_DIR=main, OM_LEFT_WRIST_DIR=wrist):
            name='left_wrist.jpg'
            p=Path(wrist)/name
            data=b'\xff\xd8wrist\xff\xd9'
            (Path(main)/name).write_bytes(data)
            self.assertIsNone(camera(name))
            p.write_bytes(data)
            self.assertIsNone(camera('../'+name))
            self.assertEqual(camera(name), data)
            state=dict(backend='anchor1',input_mode='planner',skydive=dict(ready=False))
            self.assertEqual(set(project(state,images=True)['images']), {'left_wrist'})
            os.utime(p,(1,1))
            self.assertIsNone(camera(name))
            p.unlink()
            p.symlink_to(Path(main)/name)
            self.assertIsNone(camera(name))

    def test_wrist_depth_matches_wrist_color(self):
        def jpeg(n):
            return b'\xff\xd8\xff\xfe\x00\x0eOMP1'+n.to_bytes(8,'big')+b'frame\xff\xd9'
        with TemporaryDirectory() as main, TemporaryDirectory() as wrist, patch.dict(
                os.environ, OM_RGBD_DIR=main, OM_LEFT_WRIST_DIR=wrist):
            state=dict(backend='anchor1',input_mode='planner',skydive=dict(ready=False))
            for name in ('head.jpg','depth.jpg','left_wrist_depth.jpg'):
                (Path(main)/name).write_bytes(jpeg(3))
            (Path(wrist)/'left_wrist.jpg').write_bytes(jpeg(7))
            p=Path(wrist)/'left_wrist_depth.jpg'
            self.assertIsNone(camera(p.name))
            p.write_bytes(jpeg(8))
            self.assertEqual(set(project(state,images=True)['images']), {'head','depth'})
            p.write_bytes(jpeg(7))
            self.assertEqual(set(project(state,images=True)['images']),
                             {'head','depth','left_wrist','left_wrist_depth'})
            os.utime(p,(1,1))
            self.assertEqual(set(project(state,images=True)['images']), {'head','depth'})

    def test_driver_selection(self):
        g = SimpleNamespace(physical=True)
        stop = threading.Event()
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(end_effector.create(g, stop))
            os.environ['OM_REVO2_CONFIG'] = 'legacy'
            self.assertEqual(end_effector.create(g, stop).name, 'revo2')
            os.environ['OM_END_EFFECTOR'] = 'none'
            self.assertIsNone(end_effector.create(g, stop))
            os.environ['OM_END_EFFECTOR'] = 'claw'
            self.assertIsNone(end_effector.create(g, stop).path)
            g.physical = False
            self.assertIsNone(end_effector.create(g, stop))

    def test_single_axis_gripper(self):
        revision = self.enter()
        stop = threading.Event()
        h = self.g.hands = end_effector.EndEffectors(self.g,stop,'claw',None)
        h.states['left'] = dict(at=time.monotonic())
        self.assertNotIn('right_grasp',skydive.status(self.g)['actions'])
        skydive.submit(self.g,'left_grasp',revision)
        self.ack(1)
        driver = SimpleNamespace(target=lambda prev,closed,age,dt: [int(closed)],
                                 complete=lambda sent,closed,age: True)
        device = Mock(open=AsyncMock(), read=AsyncMock(return_value=[0]),
                      write=AsyncMock(side_effect=lambda cmd:stop.set()))
        asyncio.run(asyncio.wait_for(h.side_loop(driver,'left',device),1))
        device.write.assert_awaited_once_with([1])
        device.close.assert_called_once()
        self.assertTrue(skydive.status(self.g)['ready'])

    def test_binary_targets(self):
        self.assertEqual(revo2.target([500]*6, True, .2,.05),[550]+[500]*5)
        self.assertEqual(revo2.target([500]*6, True, .31,.5),[550]*6)
        self.assertEqual(revo2.target([500]*6, False, .5,.05),[450]*6)
        with TemporaryDirectory() as path:
            p=Path(path)/'cfg'
            cfg=dict(port='/dev/ttyACM0',serial='BCXTL000000')
            p.write_text(json.dumps(dict(left=cfg,right=cfg)))
            with self.assertRaises(ValueError):
                revo2.configuration(p)

    def test_sdk_confirmation_and_loss(self):
        revision = self.enter()
        g = self.g
        stop = threading.Event()
        h = g.hands = end_effector.EndEffectors(g,stop,'revo2',None)
        h.states['left'] = dict(at=time.monotonic())
        skydive.submit(g,'left_open',revision)
        self.ack(1)
        self.assertFalse(skydive.status(g)['ready'])
        sdk = Mock()
        client = AsyncMock()
        sdk.modbus_open = AsyncMock(return_value=client)
        client.get_device_info.return_value.description='SN: BCXTL000000'
        client.get_motor_status.return_value=SimpleNamespace(positions=[35]*6,speeds=[0]*6,
                                                               states=[0]*6,currents=[0]*6)
        client.set_finger_positions_and_durations.side_effect=lambda *args:stop.set()
        def run():
            asyncio.run(asyncio.wait_for(h.side_loop(revo2,'left',revo2.Device(sdk,'left','/dev/test','BCXTL000000')),.6))
        run()
        client.set_finger_positions_and_durations.assert_awaited_once_with(126,[0]*6,[150]*6)
        self.assertTrue(skydive.status(g)['ready'])
        stop.clear()
        skydive.submit(g,'left_grasp',skydive.status(g)['revision'])
        self.ack(2)
        g.epoch='other'
        run()
        self.assertEqual(client.set_finger_positions_and_durations.await_count,1)
        self.assertFalse(h.status()['left']['ready'])

    def test_idle_reads_only_and_disconnect_disables_right_hand(self):
        sdk = Mock()
        client = AsyncMock()
        sdk.modbus_open = AsyncMock(return_value=client)
        client.get_device_info.return_value.description = 'SN: BCXTR000000'
        client.get_motor_status.side_effect = [
            SimpleNamespace(positions=[100]*6, speeds=[0]*6, states=[0]*6, currents=[0]*6),
            ConnectionError()]
        h = end_effector.EndEffectors(self.g, threading.Event(), 'revo2', None)
        asyncio.run(h.side_loop(revo2,'right',revo2.Device(sdk,'right','/dev/test','BCXTR000000')))
        client.get_device_info.assert_awaited_once_with(127)
        self.assertFalse(h.status()['right']['ready'])
        client.set_finger_positions_and_durations.assert_not_called()
        sdk.modbus_close.assert_called_once_with(client)

    def test_wrong_device(self):
        sdk=Mock()
        client=AsyncMock()
        client.get_device_info.return_value.description='SN: BCXTR000000'
        sdk.modbus_open=AsyncMock(return_value=client)
        h=end_effector.EndEffectors(self.g, threading.Event(), 'revo2', None)
        asyncio.run(h.side_loop(revo2,'left',revo2.Device(sdk,'left','/dev/test','BCXTL000000')))
        self.assertFalse(h.status()['left']['ready'])
        client.set_finger_positions_and_durations.assert_not_called()
        sdk.modbus_close.assert_called_once_with(client)
