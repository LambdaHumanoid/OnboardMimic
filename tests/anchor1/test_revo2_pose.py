import asyncio
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from onboardmimic.backends.anchor1.controller import triggers
from onboardmimic.backends.anchor1 import revo2
from onboardmimic.backends.anchor1.end_effector import EndEffectors, Trigger


class RevoPose(unittest.TestCase):
    def test_independent_controller_freshness(self):
        left = dict(source_timestamp_ns=9, fresh=True, age_ms=130,
                    payload=dict(primary=False, trigger=.75))
        d = dict(receiver_session='x', data_source='sdk', receiver_running=True,
                 updated_monotonic_ns=10**9, streams=dict(left_controller=left,
                 right_controller=dict(left, age_ms=190)))
        self.assertEqual(set(triggers(d, 1050000000)), {'left'})
        self.assertFalse(triggers(d, 1080000000))
        left['payload']['trigger'] = float('nan')
        self.assertFalse(triggers(d, 1050000000))

    def test_edges_duplicate_loss_and_reentry(self):
        hand = Trigger(revo2)
        def tick(i, value, epoch='one', session='a', stamp=None):
            return hand.step(dict(trigger=value, stamp=stamp or i, session=session,
                                  valid_until=100), epoch, [300]*6, 1+i*.05)
        self.assertIsNone(tick(1,1))
        self.assertIsNone(tick(2,0))
        self.assertIsNone(tick(3,.51))
        self.assertEqual(tick(4,.8),[350]*6)
        self.assertIsNone(tick(5,1,stamp=4))
        self.assertEqual(tick(6,.5),[400]*6)
        self.assertEqual(tick(7,0),[350]*6)
        self.assertIsNone(tick(8,1,epoch='new'))
        self.assertIsNone(tick(9,0))
        self.assertIsNone(tick(10,1,session='b'))
        self.assertIsNone(tick(11,0))
        self.assertIsNone(tick(16,1))
        self.assertIsNone(hand.step(None,'one',[0]*6,2))

    def test_sdk_writes_only_in_authorized_pose(self):
        stop = threading.Event()
        gateway = Mock(lock=threading.RLock(), epoch='e', input_mode='pose', phase='active',
                       physical=True, mode_pending=False)
        gateway.lease.owner = None
        gateway.process.pid = 13
        gateway.clock.return_value = 1.
        gateway.telemetry.return_value = dict(tilt_deg=0.)
        feedback = dict(mode_request_epoch='e',mode='pose',playing=True,transition_complete=True)
        gateway.policy_feedback = (1.,feedback)
        guard = dict(fresh=True,armed=True,wbc_pid=13,estopped=False,fenced=False)
        gateway.protection_executor.snapshot.return_value = guard
        h = EndEffectors(gateway,stop,'revo2',None)
        h.pose_enabled = True
        sdk,client = Mock(),AsyncMock()
        sdk.modbus_open = AsyncMock(return_value=client)
        client.get_device_info.return_value.description='SN: BCXTR000000'
        count = 0
        def read(sid):
            nonlocal count
            count += 1
            if count==3:guard['estopped']=True
            if count==4:stop.set()
            gateway.pose_reader.trigger.return_value = dict(trigger=float(count>1),
                stamp=count,session='pico',valid_until=time.monotonic()+.2)
            return SimpleNamespace(positions=[300]*6,speeds=[0]*6,currents=[0]*6,states=[0]*6)
        client.get_motor_status.side_effect = read
        asyncio.run(asyncio.wait_for(h.side_loop(revo2,'right',revo2.Device(sdk,'right','/dev/test','BCXTR000000')),1))
        client.set_finger_positions_and_durations.assert_awaited_once_with(127,[350]*6,[150]*6)
        gateway.pose_reader.trigger.assert_called_with('right')
        self.assertFalse(h.status()['right']['trigger_ready'])
