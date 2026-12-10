from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock
from onboardmimic_lab.collection import Collector
from onboardmimic_lab.operation_voice import RecordingVoice
from test_collection import fixture_config, active

class RecordingVoiceTests(unittest.TestCase):
    def test_readiness_start_stop_and_duplicate_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=Collector(fixture_config(Path(tmp)),active,worker=lambda raw:None)
            c.voice.close();c.voice=Mock()
            try:
                c.episode_id='e'*32;c.state='arming'
                c.voice.notify.assert_not_called()
                c.recording_started(100.)
                c.recording_started(101.)
                self.assertEqual(c.state,'recording');self.assertEqual(c.started,100.)
                c.command(dict(action='stop'));c.command(dict(action='stop'))
                self.assertEqual([x.args for x in c.voice.notify.call_args_list],[('start','e'*32),('stop','e'*32)])
            finally:c.close()

    def test_cancel_arming_does_not_claim_recording_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=Collector(fixture_config(Path(tmp)),active,worker=lambda raw:None)
            c.voice.close();c.voice=Mock()
            try:
                c.episode_id='e'*32;c.state='arming'
                c.command(dict(action='stop'));c.recording_started(100.)
                c.voice.notify.assert_not_called()
            finally:c.close()

    def test_slow_or_failed_http_does_not_block_capture(self):
        entered=threading.Event();release=threading.Event()
        def send(event):entered.set();release.wait(2);raise OSError('offline')
        v=RecordingVoice(send)
        try:
            v.notify('start','episode');self.assertTrue(entered.wait(1))
            began=time.monotonic();v.notify('stop','episode')
            self.assertLess(time.monotonic()-began,.05)
        finally:release.set();v.close()

    def test_capture_exception_announces_stop_before_finalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            def worker(raw):
                c.recording_started(100.)
                raise RuntimeError('feedback lost')
            c=Collector(fixture_config(Path(tmp)),active,worker=worker)
            c.voice.close();c.voice=Mock()
            try:
                c.command(dict(action='start',task_name='audio'))
                c.thread.join(3)
                self.assertEqual(c.state,'failed')
                self.assertEqual([x.args[0] for x in c.voice.notify.call_args_list],['start','stop'])
            finally:c.close()
