import errno
import json
import os
import struct
import threading
import socket
import time
import unittest
from unittest.mock import Mock, patch
from onboardmimic.core.protection.client import ProtectionClient


class QueryDiagnosticsTest(unittest.TestCase):
    def client(self):
        c=ProtectionClient.__new__(ProtectionClient);c.path='/fixture';c._init_diagnostics()
        c.cached={};c.identity={};c.received=0.;c.error='';return c

    def socket(self):
        s=Mock();s.__enter__=Mock(return_value=s);s.__exit__=Mock(return_value=False)
        s.getsockopt.return_value=struct.pack('3i',123,os.getuid(),0)
        s.recv.return_value=b'{"ok":true,"protocol":1,"query_diagnostics":{"failures":0}}'
        return s

    def test_failure_stage_and_errno_survive_success(self):
        for method,stage in [('connect','connect'),('sendall','send'),('recv','receive')]:
            with self.subTest(stage=stage):
                c=self.client();s=self.socket();getattr(s,method).side_effect=BrokenPipeError(errno.EPIPE,'Broken pipe')
                with patch('onboardmimic.core.protection.client.socket.socket',return_value=s):
                    with self.assertRaises(RuntimeError):c._request('status')
                failure=c.snapshot()['query_diagnostics']['last_failure']
                self.assertEqual((failure['phase'],failure['errno']),(stage,errno.EPIPE))
                s=self.socket()
                with patch('onboardmimic.core.protection.client.socket.socket',return_value=s):c._request('status')
                snapshot=c.snapshot()['query_diagnostics']
                self.assertEqual(snapshot['last_failure'],failure)
                self.assertEqual(snapshot['recent'][-1]['phase'],'complete')
                sent=json.loads(s.sendall.call_args.args[0]);self.assertEqual(sent['diagnostic_id'],snapshot['recent'][-1]['id'])
                self.assertEqual(snapshot['server'],{'failures':0})

    def test_lost_reply_rechecks_status_and_honors_fence(self):
        c=self.client();c.closed=threading.Event();c.received=time.monotonic()
        lost=self.socket();lost.recv.side_effect=socket.timeout('lost')
        retry=self.socket();retry.recv.return_value=b'{"protocol":1,"ok":true,"fenced":true,"armed":false}'
        with patch('onboardmimic.core.protection.client.socket.socket',side_effect=[lost,retry]):
            self.assertTrue(c._poll_status()['fenced'])
        self.assertFalse(c.snapshot()['armed'])
        self.assertEqual([x['action'] for x in c.query_history],['status','status'])
        self.assertEqual(c.last_query_failure['phase'],'receive')

    def test_lost_bridge_never_extends_last_good_sample(self):
        for age,attempts in [(0.,2),(.31,1)]:
            c=self.client();c.closed=threading.Event();c.received=time.monotonic()-age
            before=c.received
            lost=self.socket();lost.recv.side_effect=socket.timeout('lost')
            with patch('onboardmimic.core.protection.client.socket.socket',return_value=lost):
                with self.assertRaises(RuntimeError):c._poll_status()
            self.assertEqual(lost.recv.call_count,attempts)
            self.assertEqual(c.received,before)
            with patch('time.monotonic',return_value=before+.301):
                self.assertFalse(c.snapshot()['fresh'])

    def test_control_commands_and_rejections_are_not_retried(self):
        for action in ('reset','cancel','arm','status'):
            c=self.client();c.closed=threading.Event();c.received=time.monotonic()
            s=self.socket()
            if action=='status':s.recv.return_value=b'{"ok":false,"error":"denied"}'
            else:s.recv.side_effect=socket.timeout('lost')
            with patch('onboardmimic.core.protection.client.socket.socket',return_value=s):
                with self.assertRaises(RuntimeError):
                    if action=='status':c._poll_status()
                    else:c._request(action)
            self.assertEqual(s.sendall.call_count,1)

    def test_bounded_metadata_does_not_copy_request_payload(self):
        c=self.client();s=self.socket()
        with patch('onboardmimic.core.protection.client.socket.socket',return_value=s):
            for i in range(20):c._request('status',private_fixture='must-not-log')
        d=c.snapshot()['query_diagnostics'];self.assertEqual(len(d['recent']),16)
        self.assertNotIn('must-not-log',json.dumps(d))
        self.assertTrue(all(r['finished_ns']>=r['started_ns'] for r in d['recent']))
