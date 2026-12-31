import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from onboardmimic.core.operation_voice import OperationVoice
from onboardmimic.core.gateway import Gateway, make_server
from tests.fixtures import NativeLifecycle


class OperationVoiceTests(unittest.TestCase):
    def test_anchor_web_and_controller_announce_only_confirmed_voice_modes(self):
        from onboardmimic.backends.anchor1.adapter import AnchorBackend
        now = 100.
        g = NativeLifecycle([0.]*29, Mock(), Mock(), Mock(), backend=AnchorBackend(), clock=lambda:now)
        g.phase = 'active'
        g.operation_voice = Mock()
        g.pose_reader = Mock()
        g.pose_reader.snapshot.return_value = dict(ready=True)
        g.alive = g.feedback_safe = g.feedback_ready = g.stationary = Mock(return_value=True)
        g.backend.standing_confirmed = Mock(return_value=True)
        g.backend.standing_failure = Mock(return_value=None)
        for source, mode in [('web','pose'), ('controller','planner'),
                             ('controller','pose'), ('web','planner'), ('web','skydive')]:
            g.operation_voice.notify.reset_mock()
            old_epoch = g.epoch
            if source == 'controller':
                g.select_local_mode(mode, now+.1)
            else:
                g.select_mode(mode, {'ticket':str(now)+':web'})
            now += .2
            feedback = dict(mode=mode, playing=True, transition_complete=True, mode_request_epoch=old_epoch)
            g.policy_feedback = (now, feedback)
            g.tick_mode(now)
            g.operation_voice.notify.assert_not_called()
            feedback['mode_request_epoch'] = g.epoch
            g.tick_mode(now)
            self.assertFalse(g.mode_pending)
            if mode == 'skydive':
                g.operation_voice.notify.assert_not_called()
            else:
                g.tick_mode(now)
                g.operation_voice.notify.assert_called_once_with(mode, g.epoch+':'+mode)

    def test_preference_persists_and_suppresses_mode_and_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp)/'voice.json'
            voice = OperationVoice(Path(tmp)/'missing.sock', settings_path=settings)
            try:
                self.assertTrue(voice.settings()['enabled'])
                self.assertEqual(voice.settings({'enabled': False}), {'enabled': False})
                self.assertFalse(voice.notify('pose', 'pose-1'))
                self.assertFalse(voice.recording(dict(clip='start',event_id='start-1',at=time.monotonic()))['queued'])
                with self.assertRaises(ValueError): voice.settings({'enabled': 'false'})
            finally: voice.close()
            voice = OperationVoice(Path(tmp)/'missing.sock', settings_path=settings)
            try:
                self.assertFalse(voice.settings()['enabled'])
                self.assertTrue(voice.settings({'enabled': True})['enabled'])
            finally: voice.close()

    def test_modes_wait_for_confirmation_and_only_announce_once(self):
        now = 100.
        g = NativeLifecycle([0.]*29, Mock(), Mock(), Mock(), clock=lambda:now)
        g.phase = "active"
        g.operation_voice = Mock()
        g.pose_reader = Mock()
        g.pose_reader.snapshot.return_value = dict(ready=True)
        for mode in ('pose', 'planner'):
            g.begin_mode(mode)
            g.operation_voice.notify.reset_mock()
            g.policy_feedback = (now, dict(mode=mode, playing=True, pose_entry_progress=0))
            g.tick_mode(now)
            g.operation_voice.notify.assert_not_called()
            now += .2
            g.policy_feedback = (now, dict(mode=mode, playing=True, pose_entry_progress=1.))
            g.tick_mode(now); g.tick_mode(now)
            g.operation_voice.notify.assert_called_once_with(mode, g.epoch+':'+mode)
            self.assertFalse(g.mode_pending)

    def test_audio_failure_cannot_fail_mode_transition(self):
        g = NativeLifecycle([0.]*29, Mock(), Mock(), Mock(), clock=lambda:100.)
        g.phase = "active"
        g.operation_voice = Mock();g.operation_voice.notify.side_effect = RuntimeError('speaker unavailable')
        g.begin_mode('planner');g.policy_feedback=(100.2, dict(mode='planner', playing=True))
        g.tick_mode(100.2)
        self.assertFalse(g.mode_pending)

    def test_dedup_expiry_and_fixed_vocabulary(self):
        with patch.object(OperationVoice, '_run'):
            v=OperationVoice('/unused', clock=lambda:100.)
            try:
                self.assertTrue(v.notify('start','episode:start',100.))
                self.assertFalse(v.notify('start','episode:start',100.))
                self.assertFalse(v.notify('stop','old',96.))
                self.assertFalse(v.notify('stop','future',101.))
                self.assertFalse(v.notify('stop','nan',float('nan')))
                with self.assertRaises(ValueError):v.notify('arbitrary text','id')
                self.assertEqual(v.pending.qsize(),1)
            finally:v.close()

    def test_audio_socket_is_asynchronous_and_cannot_touch_protection_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'voice.sock');received=[];done=threading.Event()
            with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as server:
                server.bind(path);server.listen(1);server.settimeout(2)
                def serve():
                    conn,_=server.accept()
                    with conn:
                        received.append(json.loads(conn.recv(2048)))
                        conn.sendall(b'{"protocol":1,"ok":true,"queued":true}')
                    done.set()
                t=threading.Thread(target=serve);t.start()
                events=[]
                v=OperationVoice(path, history=events)
                try:
                    self.assertTrue(v.notify('pose','mode:1'))
                    self.assertTrue(done.wait(2))
                    self.assertEqual(received,[dict(protocol=1,action='operation_voice',clip='pose')])
                    self.assertFalse(hasattr(v,'cached'))
                finally:v.close();t.join()
                self.assertEqual([e['stage'] for e in events], ['queued','bridge'])
                self.assertTrue(events[1]['accepted'])
                self.assertLessEqual(events[1]['start_ns'],events[1]['end_ns'])

    def test_http_recording_notifications_are_authenticated_and_not_motion(self):
        g=Gateway([]);g.operation_voice=Mock();g.operation_voice.recording.return_value={'queued':True}
        g.request=Mock(side_effect=AssertionError('No control request'))
        server=make_server(g,'x'*32);t=threading.Thread(target=server.serve_forever);t.start()
        try:
            url='http://127.0.0.1:'+str(server.server_port)+'/api/notifications/recording'
            body=json.dumps(dict(clip='start',event_id='episode:start',at=time.monotonic())).encode()
            with self.assertRaises(HTTPError):urlopen(Request(url,data=body))
            g.operation_voice.recording.assert_not_called()
            with urlopen(Request(url,data=body,headers={'Authorization':'Bearer '+'x'*32})) as response:
                self.assertTrue(json.load(response)['queued'])
            g.request.assert_not_called()
        finally:server.shutdown();server.server_close();t.join()
