import unittest

import numpy as np

from onboardmimic.backends.sonic.native.process_receiver import execution_evidence

from onboardmimic.backends.anchor1.token_replay import reconstructed_input


class TokenReplayTest(unittest.TestCase):
    def test_idle_replay_does_not_contend_for_control(self):
        from onboardmimic.backends.anchor1.replay import AnchorReplay
        replay = AnchorReplay.__new__(AnchorReplay)
        for replay.state in ('empty','loaded','completed','failed','stopped'):
            replay.step()  # No gateway or lock needed.

    def test_reconstructed_layout(self):
        token = np.arange(64)
        history = np.arange(930) + 1
        data = reconstructed_input(token, live_proprio=history)
        self.assertEqual(data.shape, (1319,))
        self.assertEqual(data.dtype, np.float32)
        np.testing.assert_array_equal(data[:64], token)
        np.testing.assert_array_equal(data[64:388], 0)
        np.testing.assert_array_equal(data[388:1318], history)
        self.assertEqual(data[-1], 0)

    def test_binary_plan_preserves_float32_and_nonzero_source_ids(self):
        import struct
        from onboardmimic.backends.sonic.native.replay_loader import _decode_anchor, _encode_anchor
        tokens = [[(i+j)/77 for j in range(64)] for i in range(23)]
        ids = ['parquet:abc:'+str(i) for i in range(99,122)]
        raw = _encode_anchor(dict(tokens=tokens,source_indices=list(range(99,122)),
                                  source_reference_ids=ids,id='plan'))
        decoded = _decode_anchor(raw)
        self.assertEqual(decoded['id'],'plan')
        self.assertEqual(list(decoded['source_indices']),list(range(99,122)))
        self.assertEqual(list(decoded['source_reference_ids']),ids)
        for i in range(0,23,10):
            expected = [list(struct.unpack('<64f',struct.pack('<64f',*r))) for r in tokens[i:i+10]]
            self.assertEqual(decoded['tokens'][i:i+10],expected)
        for bad in (raw[:-1],raw+b'x',b'',b'bad!'+raw[4:]):
            with self.assertRaises(ValueError):
                _decode_anchor(bad)

    def test_invalid_frames(self):
        token, history = np.zeros(64), np.zeros(930)
        for bad in (np.zeros(63), np.zeros((1,64)), [True]*64, [np.nan]*64,
                    [1e50]*64, ['0']*64):
            with self.assertRaises(ValueError):
                reconstructed_input(bad, live_proprio=history)
        for bad in (np.zeros(1319), np.zeros((10,93)), [np.inf]*930):
            with self.assertRaises(ValueError):
                reconstructed_input(token, live_proprio=bad)


class ReplayEvidenceTest(unittest.TestCase):
    def test_plan_to_protected_handoff(self):
        for stop_after in (None, 25, 55):
            with self.subTest(stop_after=stop_after):
                self._check_handoff(stop_after)

    def _check_handoff(self, stop_after):
        from collections import deque
        import json
        import threading
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        from tests.anchor1.test_recording import Wire, inputs
        from onboardmimic.backends.anchor1.replay import AnchorReplay
        from onboardmimic.backends.anchor1.token_replay import Cursor
        from onboardmimic.core.execution.software import fingerprint
        wire=Wire()
        first=wire.send(0)
        spec=wire.join.spec
        frames=[]
        for i in range(20):
            sample=dict(index=i,timestamp_monotonic_ns=10+i*20000000,timestamp_realtime_ns=100+i*20000000,
                        reference=dict(token_state=[i/21]*64),state=dict(body_q=[0]*29,body_dq=[0]*29,gravity=[0,0,-1]))
            frames.append(dict(offset_ns=i*20000000,sample=sample))
        plan=dict(schema='onboardmimic.lab.reference-plan',schema_version=2,controller_spec=spec,
                  sample_profile='lerobot_body_v21',reference_evidence='consumed_at_capture',
                  contract_sha256=fingerprint(spec),source_sha256='f'*64,segment_index=0,frames=frames)
        receiver=NS(lock=threading.RLock(),join=wire.join,error=None,stop=threading.Event(),replay_evidence=deque())
        now=lambda:wire.at/1e9+.01
        g=Mock(lock=threading.RLock(),native_consumption=receiver,clock=now,physical=True,phase='active',
               input_mode='planner',mode_pending=False,process=NS(pid=7),lease=Mock(owner=None))
        g.backend.id='anchor1'
        g.backend.standing_failure.return_value=None
        g.policy_feedback=(now(),dict(mode='planner',playing=True,token_enabled=True))
        g.protection_executor.snapshot.return_value=dict(configured=True,fresh=True,armed=True,fenced=False,
            estopped=False,takeover_requested=False,wbc_pid=7,bridge_pid=8,generation=4,stream=11,
            recording_identity=dict(wbc_pid=7,bridge_pid=8,generation=4,native_executable='a'*64,bridge_executable='b'*64))
        r=AnchorReplay(g,'unused',clock=now,start_worker=False)
        r.load_bytes(json.dumps(dict(plan=plan)).encode())
        self.assertEqual(g.input_mode,'planner')
        r.start('test')
        cursor=Cursor(r.run)
        for i in range(1,221):
            if i-1==stop_after:
                r.return_to_planner()
            pb,e=cursor.tick(r.window(),now())
            raw=inputs(i,wire.at)[0]
            raw['replay']=e
            if pb:
                raw['token']=list(pb['token'])
                raw['decoder_input'][:64]=raw['token']
                raw['decoder_input'][-1]=0.
            with unittest.mock.patch('onboardmimic.backends.anchor1.recording.MODES',('planner',)*3):
                row=wire.send(i,result=raw)
            self.assertIsNotNone(row)
            if e['scheduled_frame']:receiver.replay_evidence.append(execution_evidence(row))
            r.step()
            if not r.busy:break
        self.assertTrue(r.status()['completion_ack'],r.status())
        self.assertEqual(i,(stop_after or 49+20)+150)
        self.assertEqual(r.frame,{None:19,25:None,55:5}[stop_after])
        self.assertEqual(r.reason,'operator_stop' if stop_after else 'completed')
        self.assertEqual(g.input_mode,'planner')
        g.halt.assert_not_called()

    def test_end_and_manual_return_use_150_ticks_from_current_weight(self):
        from onboardmimic.backends.anchor1.token_replay import Cursor
        for steps in (1, 25, 50, 51, 52):
            with self.subTest(steps=steps):
                c=Cursor(1)
                window=dict(run=1,heartbeat=0,total=3,base=0,tokens=[[n]*64 for n in range(3)],stop=False)
                for i in range(steps):
                    pb,e=c.tick(window,0)
                    self.assertEqual(e['scheduled_frame'],i>=49)
                weights=[pb['weight']]
                frames=c.frame
                for i in range(150):
                    window.update(stop=steps<52 and i in (0,30),tokens=[])
                    out,e=c.tick(window,0)
                    self.assertFalse(e['scheduled_frame'])
                    self.assertEqual(c.frame,frames)
                    self.assertEqual(e['phase'],'returning' if i<149 else 'planner')
                    if i<149:
                        self.assertEqual(out['token'],pb['token'])
                        weights.append(out['weight'])
                self.assertIsNone(out)
                weights.append(0.)
                self.assertTrue(all(0<a-b<=.01001 for a,b in zip(weights,weights[1:])))
                self.assertLess(weights[0]-weights[1],.00014)
                self.assertLess(weights[-2],.00014)
                self.assertIsNone(c.tick(window,0)[0])

    def test_return_still_requires_fresh_authorization(self):
        from onboardmimic.backends.anchor1.token_replay import Cursor
        c=Cursor(1)
        window=dict(run=1,heartbeat=0,total=2,base=0,tokens=[[0]*64],stop=False)
        c.tick(window,0)
        window['stop']=True
        c.tick(window,.02)
        with self.assertRaisesRegex(RuntimeError,'authorization expired'):
            c.tick(window,.15)
        self.assertIsNone(Cursor(1).tick(window,0)[0])

    def test_runner_deadline_and_ownership(self):
        from onboardmimic.backends.anchor1.token_replay import Cursor
        for run,now in [(3,.01),(1,.16)]:
            with self.assertRaises(RuntimeError):
                Cursor(1).tick(dict(run=run,heartbeat=0),now)
