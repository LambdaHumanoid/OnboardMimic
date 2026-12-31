import unittest
from unittest.mock import Mock, patch
import msgpack
from onboardmimic.backends.reference.live_feedback import LiveFeedback


class LiveFeedbackTest(unittest.TestCase):
    def test_delayed_independent_channel_uses_newer_measured_control_state(self):
        sock=Mock();sock.poll.return_value=True
        context=Mock();context.socket.return_value=sock
        reader=LiveFeedback(context,1234,'owned-key')
        old=dict(schema=1,key='owned-key',received_at=99.965,sequence=5,body={'motor_state':[{'motorstate':7}]})
        fresh=dict(received_at=99.998,body={'motor_state':[{'motorstate':9}]})
        sock.recv.return_value=msgpack.packb(old,use_bin_type=True)
        with patch('time.monotonic',return_value=100.):
            self.assertEqual(reader.latest(fresh),fresh)
            self.assertEqual(reader.diagnostic['selected'],'control')
            self.assertEqual(reader.diagnostic['independent_sequence'],5)
            self.assertEqual(reader.latest(dict(received_at=99.96,body={})),old)
            self.assertEqual(reader.diagnostic['selected'],'independent')
        sock.poll.return_value=False
        with patch('time.monotonic',return_value=100.06):
            with self.assertRaisesRegex(ValueError,'stale'):reader.latest(fresh)
        # An actually new measurement is permitted even if the other stream stopped.
        with patch('time.monotonic',return_value=100.1):
            newest=dict(received_at=100.099,body={})
            self.assertEqual(reader.latest(newest),newest)
        reader.close()

    def test_fresh_state_is_independent_of_old_control_packet(self):
        sock=Mock();sock.poll.return_value=True
        context=Mock();context.socket.return_value=sock
        reader=LiveFeedback(context,1234,'owned-key')
        packet=dict(schema=1,key='owned-key',received_at=99.999,body=dict(motor_state=[]))
        sock.recv.return_value=msgpack.packb(packet,use_bin_type=True)
        with patch('time.monotonic',return_value=100.):
            self.assertEqual(reader.latest()['received_at'],99.999)
        # No incoming packet cannot turn an old sample into a fresh one.
        sock.poll.return_value=False
        with patch('time.monotonic',return_value=100.06):
            with self.assertRaisesRegex(ValueError,'stale'):reader.latest()
        reader.close()

    def test_rejects_foreign_identity_future_and_missing_timestamps(self):
        for extra in (dict(key='foreign'),dict(schema=9),dict(received_at=101.),dict(received_at=None)):
            with self.subTest(extra=extra):
                sock=Mock();sock.poll.return_value=True
                context=Mock();context.socket.return_value=sock
                reader=LiveFeedback(context,1234,'owned-key')
                packet=dict(schema=1,key='owned-key',received_at=99.999,body={});packet.update(extra)
                sock.recv.return_value=msgpack.packb(packet,use_bin_type=True)
                with patch('time.monotonic',return_value=100.):
                    with self.assertRaises(ValueError):reader.latest()
                reader.close()
