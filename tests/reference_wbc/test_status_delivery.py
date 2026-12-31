import time
import unittest
from onboardmimic.backends.reference.status_delivery import StatusDelivery, latest_publisher


class StatusDeliveryTest(unittest.TestCase):
    def test_waiting_for_lock_never_refreshes_status(self):
        d = StatusDelivery()
        packet = dict(key='k',pid=1,session='s',at=10.,attempted_output_sequence=1)
        self.assertFalse(d.accept(packet,10.11,'k',1,'s',received_at=10.01))
        self.assertFalse(d.accept(packet,10.05,'k',1,'s',received_at=9.99))
        self.assertTrue(d.accept(packet,10.05,'k',1,'s',received_at=10.01))
        self.assertEqual(d.accepted['received_at'],10.01)

    def test_identity_deadline_and_sequence_checks(self):
        d=StatusDelivery()
        value=dict(key='k',pid=1,session='s',at=10.,attempted_output_sequence=1)
        self.assertTrue(d.accept(value,10.01,'k',1,'s'))
        for changes in (dict(key='x'),dict(pid=2),dict(session='x'),dict(at=9.),
                        dict(at=11.),dict(at=None),dict(at=10.01),dict(at=9.999,attempted_output_sequence=2)):
            self.assertFalse(d.accept(dict(value,**changes),10.02,'k',1,'s'))
        self.assertEqual(d.accepted['sequence'],1)
        self.assertTrue(d.accept(dict(value,at=10.03,attempted_output_sequence=2),10.04,'k',1,'s'))
        self.assertEqual(d.snapshot()['accepted']['sent_at'],10.03)
        self.assertTrue(d.accept(dict(value,pid=2,session='new',at=10.05),10.06,'k',2,'new'))

    def test_burst_keeps_newest_status_instead_of_dropping_it(self):
        self.check_latest('inproc')

    def test_tcp_receives_next_policy_tick_after_burst(self):
        self.check_latest('tcp')

    def check_latest(self, transport):
        import zmq
        ctx=zmq.Context();pub=latest_publisher(ctx);sub=ctx.socket(zmq.SUB)
        sub.setsockopt(zmq.SUBSCRIBE,b'');sub.setsockopt(zmq.CONFLATE,1)
        if transport=='inproc':
            pub.bind('inproc://status');sub.connect('inproc://status')
        else:
            port=pub.bind_to_random_port('tcp://127.0.0.1');sub.connect('tcp://127.0.0.1:%d'%port)
        try:
            deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                pub.send(b'ready')
                if sub.poll(10):sub.recv();break
            else:self.fail('subscriber did not connect')
            # Exercise the conflating queue directly in-process. TCP PUB/SUB
            # is lossy, so also check recovery at the next real 50 Hz tick.
            for i in range(2000):pub.send(str(i).encode())
            target=b'1999'
            if transport=='tcp':
                time.sleep(.02)
                target=b'2000'
                pub.send(target)
            last=None;deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                if sub.poll(20):last=sub.recv()
                if last==target:break
            self.assertEqual(last,target)
        finally:
            pub.close(0);sub.close(0);ctx.term()
