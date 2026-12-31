import json
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from onboardmimic_lab.recording_monitor import RecordingMonitor
from onboardmimic_lab.adapters.reference_capture import ReferenceCapture, recording_status
from onboardmimic_lab.contracts import fingerprint
from test_sonic_native import fixtures


class RecordingMonitorTest(unittest.TestCase):
    def test_hung_query_expires_without_blocking_and_late_failure_is_latched(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def query(observe):
            calls.append(1)
            if len(calls) > 1:
                entered.set(); release.wait(2)
                raise ValueError('session changed')
        m = RecordingMonitor(query, interval=.02, request_limit=.1, max_age=.2)
        try:
            m.start(); self.assertTrue(entered.wait(1))
            began=time.monotonic();m.check();self.assertLess(time.monotonic()-began,.05)
            time.sleep(.12)
            with self.assertRaisesRegex(ValueError,'query timed out'):m.check()
            release.set();m.thread.join(1)
            with self.assertRaisesRegex(ValueError,'session changed'):m.check()
        finally:release.set();m.close()

    def test_contract_change_stops_monitor(self):
        spec,_=fixtures()
        good=dict(state='active',input_mode='pose',lab=dict(session_id='session',contract_sha256=fingerprint(spec),record_ready=True))
        bad=dict(state='active',lab=dict(good['lab'],contract_sha256='changed'))
        read=Mock(side_effect=[good,bad])
        m=RecordingMonitor(lambda observe:recording_status(read,spec,'session',observe),interval=.01)
        try:
            m.start();m.thread.join(1)
            with self.assertRaisesRegex(ValueError,'contract changed'):m.check()
        finally:m.close()

    def test_capture_keeps_receiving_during_320ms_status_query(self):
        import zmq
        spec,_=fixtures()
        good=dict(state='active',input_mode='pose',lab=dict(session_id='session',record_ready=True,
                                                        contract_sha256=fingerprint(spec)))
        stop=threading.Event(); in_query=threading.Event(); queried=threading.Event()
        calls=[]; errors=[]; received=[]; rows=[]
        def status():
            calls.append(1)
            if len(calls)==2:
                with owner.lock:
                    in_query.set();time.sleep(.32);in_query.clear();queried.set()
            return good
        class Raw:
            def __init__(self):
                self.spec=spec;self.manifest=dict(session_id='session',counts={});self.diagnostic_context={}
            def append(self,name,row):rows.append(row)
            def controller(self,sample,received_ns,**kwargs):
                age=(received_ns-sample['timestamp_monotonic_ns'])/1e9
                if not 0<=age<=.25:raise ValueError('controller timestamp is stale or not local')
                received.append((sample['index'],age,in_query.is_set()))
            def video(self,payload):pass
        camera=SimpleNamespace(begin=lambda:None,end=lambda:None,
            drain=lambda:[(b'video',time.monotonic_ns(),time.time_ns(),[1])])
        context=zmq.Context();pub=context.socket(zmq.PUB);pub.setsockopt(zmq.LINGER,0)
        port=pub.bind_to_random_port('tcp://127.0.0.1')
        with tempfile.TemporaryDirectory() as root:
            owner=SimpleNamespace(root=root,config=dict(telemetry_endpoint='tcp://127.0.0.1:'+str(port)),
                camera=camera,runtime_status=status,stop_event=stop,lock=threading.Lock(),recording_started=Mock())
            def capture():
                try:ReferenceCapture.record(owner,Raw())
                except Exception as exc:errors.append(exc)
            thread=threading.Thread(target=capture);thread.start()
            try:
                begin=time.monotonic();index=0
                while time.monotonic()-begin<1.25:
                    index+=1
                    pub.send_multipart([b'oml/controller/v2-draft',json.dumps(dict(index=index,
                        timestamp_monotonic_ns=time.monotonic_ns(),session_id='session',reference_evidence='consumed')).encode()])
                    time.sleep(.02)
            finally:
                stop.set();thread.join(2);pub.close();context.term()
            self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
            self.assertTrue(queried.is_set());self.assertGreater(sum(x[2] for x in received),8)
            indices=[x[0] for x in received]
            self.assertEqual(indices,list(range(indices[0],indices[-1]+1)))
            self.assertTrue(any(r.get('event')=='recording_readiness_query' and r['wall_ms']>=300 for r in rows))
            owner.recording_started.assert_called_once()
