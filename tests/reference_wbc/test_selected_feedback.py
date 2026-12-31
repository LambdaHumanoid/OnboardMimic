import time
import unittest
import uuid
from unittest.mock import patch
import msgpack
import zmq
from onboardmimic.backends.reference.live_feedback import SelectedFeedback
from onboardmimic.robots.unitree_g1.continuity.selected import SelectedPublisher, endpoint
from onboardmimic.robots.unitree_g1.continuity.state_mux import Frame, StateMux


class SelectedTest(unittest.TestCase):
    def setUp(self):
        ctx = zmq.Context()
        self.addCleanup(ctx.destroy, linger=0)
        session = uuid.uuid4().hex
        self.pub = SelectedPublisher(ctx, session)
        self.addCleanup(self.pub.close)
        self.reader = SelectedFeedback(ctx, session)
        self.addCleanup(self.reader.close)
        self.mux = StateMux()
        self.selection = dict(session=session, source='primary', generation=1)
        self.seq = 0

    def send(self, at, source='primary', fault=0):
        self.seq += 1
        for topic, data, tick in [('rt/lowstate',dict(tick=self.seq,motor_state=[dict(motorstate=fault)]),self.seq),
                                  ('rt/secondary_imu',dict(gyroscope=[0.,1.,2.]),None)]:
            frame = Frame(source,topic,'reader',self.seq,at,msgpack.packb(data),tick)
            self.assertTrue(self.mux.ingest(frame, at))
        for f in self.mux.select(at):
            self.pub.publish(self.mux, f, at+.0001)

    def first(self):
        for i in range(50):
            at = 10+i*.005
            self.send(at)
            if self.reader.socket.poll(10):
                with patch('time.monotonic',return_value=at+.001):
                    return self.reader.latest(self.selection)['received_at']
        self.fail('No local selected feedback')

    def test_gateway_feed_paused_native_feed_continues_then_stales(self):
        at = self.first()
        self.send(at+.08, fault=7)
        self.assertTrue(self.reader.socket.poll(200))
        with patch('time.monotonic', return_value=at+.084):
            sample = self.reader.latest(self.selection)
        self.assertEqual(sample['received_at'],at+.08)
        self.assertEqual(sample['secondary_feedback_at'],at+.08)
        self.assertEqual(sample['body']['motor_state'][0]['motorstate'],7)
        with patch('time.monotonic', return_value=at+.131):
            with self.assertRaisesRegex(ValueError,'stale'):
                self.reader.latest(self.selection)

    def test_handover_requires_authorized_generation(self):
        at = self.first()
        self.send(at+.07,'standby')
        self.assertTrue(self.reader.socket.poll(200))
        with patch('time.monotonic',return_value=at+.071):
            with self.assertRaisesRegex(ValueError,'source changed'):
                self.reader.latest(self.selection)
            selection=dict(self.selection,source='standby',generation=2)
            self.assertEqual(self.reader.latest(selection)['received_at'],at+.07)

    def test_invalid_and_replayed_packet(self):
        with self.assertRaises(ValueError): endpoint('../foreign')
        at = self.first()
        with self.assertRaises(ValueError):
            self.reader.latest(dict(self.selection,session='other'))
        self.pub.socket.send(msgpack.packb(self.reader.packet,use_bin_type=True))
        self.assertTrue(self.reader.socket.poll(200))
        with self.assertRaisesRegex(ValueError,'regressed'):
            self.reader.latest(self.selection)
        with patch('time.monotonic',return_value=at-.001):
            with self.assertRaisesRegex(ValueError,'timestamp'):
                self.reader.latest(self.selection)
