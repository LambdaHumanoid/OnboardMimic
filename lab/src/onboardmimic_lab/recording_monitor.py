"""Bounded readiness checks off the capture thread; no controller commands."""
import threading
import time


class RecordingMonitor:
    def __init__(self, validate, *, interval=.5, request_limit=1., max_age=1.5):
        self.validate = validate
        self.interval, self.request_limit, self.max_age = interval, request_limit, max_age
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.error = None
        self.checked = None
        self.pending = None
        self.events = []
        self.thread = None

    def _query(self):
        began, cpu = time.monotonic(), time.thread_time_ns()
        observations = []
        with self.lock: self.pending = began
        error = None
        try: self.validate(lambda status: observations.append((time.monotonic_ns(), status)))
        except Exception as exc: error = str(exc)
        ended = time.monotonic()
        if ended-began > self.request_limit:
            error = error or 'runtime recording readiness query timed out'
        timing = dict(event='recording_readiness_query', started_monotonic_ns=int(began*1e9),
                      finished_monotonic_ns=int(ended*1e9), wall_ms=(ended-began)*1000,
                      thread_cpu_ms=(time.thread_time_ns()-cpu)/1e6, error=error)
        with self.lock:
            self.pending = None
            if len(self.events) >= 8:
                error = error or 'runtime recording readiness observations overflow'
            else: self.events.append((observations, timing))
            if error: self.error = error
            else: self.checked = began
        return ended-began

    def start(self):
        # Initial validation precedes subscribing: no incoming frames can queue
        # behind this call. Only later queries run in the worker.
        elapsed = self._query()
        self.check()
        def run():
            delay = max(0., self.interval-elapsed)
            while not self.closed.wait(delay):
                elapsed_query = self._query()
                with self.lock:
                    if self.error: return
                delay = max(0., self.interval-elapsed_query)
        self.thread = threading.Thread(target=run, name='recording-readiness', daemon=True)
        self.thread.start()

    def drain(self):
        with self.lock:
            events, self.events = self.events, []
        return events

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            return dict(checked_age_ms=None if self.checked is None else (now-self.checked)*1000,
                        pending_age_ms=None if self.pending is None else (now-self.pending)*1000,
                        error=self.error)

    def check(self):
        s = self.snapshot()
        if s['error']: raise ValueError(s['error'])
        if s['pending_age_ms'] is not None and s['pending_age_ms'] > self.request_limit*1000:
            raise ValueError('runtime recording readiness query timed out')
        if s['checked_age_ms'] is None or s['checked_age_ms'] > self.max_age*1000:
            raise ValueError('runtime recording readiness monitor expired')

    def close(self):
        self.closed.set()
        if self.thread: self.thread.join(timeout=.1)
