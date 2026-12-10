"""Optional OM audio notifications. No imports from OM; capture never waits for HTTP."""
import logging
import queue
import threading
import time


class RecordingVoice:
    def __init__(self, send):
        self.send = send
        self.pending = queue.Queue(maxsize=8)
        self.closed = threading.Event()
        self.thread = None
        if callable(send):
            self.thread = threading.Thread(target=self._run, daemon=True, name='recording-voice')
            self.thread.start()

    def notify(self, clip, episode):
        if not self.thread or self.closed.is_set(): return
        try: self.pending.put_nowait(dict(clip=clip, event_id=episode+':'+clip, at=time.monotonic()))
        except queue.Full: pass

    def _run(self):
        while not self.closed.is_set():
            try: event = self.pending.get(timeout=.1)
            except queue.Empty: continue
            if time.monotonic()-event['at'] > 3: continue
            try: self.send(event)
            except Exception as exc:
                logging.getLogger(__name__).warning('recording_voice_unavailable: %s', exc)

    def close(self):
        self.closed.set()
        if self.thread: self.thread.join(timeout=1.2)
