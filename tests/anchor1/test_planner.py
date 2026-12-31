import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from onboardmimic.backends.anchor1 import resources
from onboardmimic.backends.anchor1.planner import Planner, window
from onboardmimic.core.commands import PlannerLease
from onboardmimic.core.registry import select


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.worker = Mock(tuning=dict(command_yaw_rate_rad_s=.25,
            command_inplace_yaw_rate_rad_s=.4, command_yaw_acceleration_rad_s2=.5,
            blend_frames=8, replan_interval_s=1., look_ahead_frames=2))
        self.worker.receive.return_value = None
        self.frames = np.zeros((61,5,7))
        self.frames[:,:,3] = 1.
        self.frames[:,:,0] = np.arange(61)[:,None]/100
        self.state = dict(q=[0.]*29, quaternion=[1.,0.,0.,0.])
        self.cmd = dict(session=1, move='left', turn='', speed=.3, deadline=1.55)
        self.p = Planner(self.worker,lambda s: (self.frames[0,:,:3],self.frames[0,:,3:]))

    def sample(self,t=1.):
        return self.p.sample(self.cmd,self.state,t)

    def warm(self):
        self.state['dq'] = [0.]*29
        for i in range(10):
            self.assertIsNone(self.p.sample(None,self.state,.8+i*.02,standing=True))
        self.assertEqual(self.p.phase,'warming')
        self.worker.send.assert_called_once()
        idle = self.worker.send.call_args.args[0]
        self.assertTrue(idle['reset'])
        self.assertEqual((idle['mode'],idle['speed'],idle['move']),(0,0.,[0.]*3))

    def test_warm_is_single_use_and_never_emits_idle_plan(self):
        self.warm()
        self.worker.receive.return_value = self.frames
        for i in range(5):
            self.assertIsNone(self.p.sample(None,self.state,1.+i*.02,standing=True))
        self.assertEqual(self.p.phase,'ready')
        self.worker.send.assert_called_once()
        self.assertIsNone(self.p.sample(self.cmd,self.state,1.1,standing=True))
        self.assertEqual(self.p.phase,'planning')
        self.assertFalse(self.worker.send.call_args.args[0]['reset'])
        self.assertIsNotNone(self.p.sample(self.cmd,self.state,1.12,standing=True))
        self.assertEqual(self.p.phase,'walking')
        self.assertIsNone(self.p.sample(None,self.state,1.14,standing=True))
        self.assertEqual(self.p.phase,'settling')
        self.assertIsNone(self.p.warm_q)

    def test_release_while_warming_never_queues_walk(self):
        self.warm()
        self.assertIsNone(self.p.sample(self.cmd,self.state,1.,standing=True))
        self.worker.receive.return_value = self.frames
        self.assertIsNone(self.p.sample(None,self.state,1.02,standing=True))
        self.worker.send.assert_called_once()
        self.assertEqual(self.p.phase,'ready')

    def test_mode_exit_and_changed_posture_invalidate_neutral_context(self):
        for leave in (True,False):
            self.setUp()
            self.warm()
            self.state['q'][0] = 0. if leave else .2
            self.worker.receive.return_value = self.frames
            self.assertIsNone(self.p.sample(None,self.state,1.,standing=not leave))
            self.assertIsNone(self.p.sample(self.cmd,self.state,1.02,standing=True))
            self.assertTrue(self.worker.send.call_args.args[0]['reset'])
            self.assertEqual(self.worker.send.call_args.args[0]['q'],self.state['q'])

    def test_release_discards_inflight_and_restarts_from_feedback(self):
        self.assertIsNone(self.sample())
        self.assertEqual(self.worker.send.call_args.args[0]['move'],[0.,1.,0.])
        self.assertIsNone(self.p.sample(None,self.state,1.02))
        self.worker.receive.return_value = self.frames
        self.cmd.update(session=2, move='backward')
        self.state['q'][0] = .1
        self.assertIsNone(self.sample(1.04))
        req = self.worker.send.call_args.args[0]
        self.assertTrue(req['reset'])
        self.assertEqual(req['q'][0],.1)
        self.assertEqual(req['move'],[-1.,0.,0.])

    def test_window_and_expiry(self):
        self.sample()
        self.worker.receive.return_value = self.frames
        for i in range(10):
            pos,quat = self.sample(1.02+i*.02)
        np.testing.assert_allclose(pos[:,0,0],[.08,.09,.1,.11,.12])
        np.testing.assert_allclose(np.linalg.norm(quat,axis=2),1.)
        np.testing.assert_allclose(window(self.frames,0)[0][:,0,0],[0,0,.01,.02,.03])
        self.assertIsNone(self.sample(1.55))
        self.assertIsNone(self.p.frames)
        self.assertTrue(self.p.settle)

    def test_timeout_latched_until_next_lease(self):
        self.sample()
        self.cmd['deadline'] = 2.
        self.worker.receive.return_value = self.frames
        self.assertIsNone(self.sample(1.9))
        self.assertIn('expired',self.p.error)
        self.assertIsNone(self.sample(1.92))
        self.worker.send.assert_called_once()

    def test_replan_with_no_result_returns_standing(self):
        self.sample()
        self.worker.receive.return_value = self.frames
        self.sample(1.02)
        self.worker.receive.return_value = None
        for i in range(1,62):
            now = 1.02+i*.02
            self.cmd['deadline'] = now+.5
            ref = self.sample(now)
        self.assertIsNone(ref)
        self.assertIn('horizon',self.p.error)
        self.assertEqual(self.worker.send.call_count,2)

    def test_enables_only_configured_anchor_and_retains_single_owner(self):
        with patch.object(resources,'planner_available',return_value=True):
            _,b = select(backend='anchor1')
        self.assertIn('planner',b.capabilities)
        self.assertEqual([m.id for m in b.modes],['planner','pose','skydive'])
        g = SimpleNamespace(lease=PlannerLease(max_speed=b.max_speed),input_mode='planner',
                            mode_pending=False,phase='active',pose_reader=None,policy_feedback=None)
        b.standing_confirmed = Mock(return_value=True)
        cmd = dict(client='a',seq=1,move='forward')
        with self.assertRaises(ValueError):
            b.accept_command(g,dict(cmd,speed=.6),1.)
        b.accept_command(g,cmd,1.)
        self.assertEqual(b.locomotion(g,1.1)['move'],'forward')
        b.command_tick(g,{},1.1)
        self.assertEqual(g.last_packet['locomotion']['move'],'forward')
        with self.assertRaises(ValueError):
            b.accept_command(g,dict(cmd,client='b'),1.2)
        self.assertIsNone(b.locomotion(g,1.56))
        b.command_tick(g,{},1.56)
        self.assertNotIn('locomotion',g.last_packet)
        self.assertIsNone(g.lease.owner)
        g.input_mode = 'pose'
        self.assertIsNone(b.locomotion(g,1.3))
        self.assertFalse(b.command_allowed(g))
