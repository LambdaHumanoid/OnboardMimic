"""Cyclic GC policy for the disposable inference child, never the OM runtime.

Control packets and evidence are acyclic trees in bounded buffers. Reference
counting still frees them normally; full heap scans happen before control.
"""
from collections import deque
import gc
import threading
import time


class ControlGC:
    def __init__(self):
        self.count = 0
        self.pause_ns = 0
        self.events = deque(maxlen=16)
        self.started = {}
        self.active = False

    def start(self):
        self.was_enabled = gc.isenabled()
        gc.disable()
        try:
            began = time.monotonic_ns()
            self.startup_collected = gc.collect()
            self.startup_ms = (time.monotonic_ns()-began)/1e6
            gc.callbacks.append(self.callback)
            self.active = True
        except BaseException:
            if self.was_enabled: gc.enable()
            raise

    def callback(self, phase, info):
        key = (threading.get_native_id(), info['generation'])
        if phase == 'start':
            self.started[key] = time.monotonic_ns()
        elif phase == 'stop':
            began = self.started.pop(key, None)
            if began is not None:
                end = time.monotonic_ns()
                self.count += 1
                self.pause_ns += end-began
                self.events.append(dict(thread_id=key[0], generation=key[1],
                    started_ns=began, finished_ns=end, duration_ms=(end-began)/1e6,
                    collected=info['collected']))

    def snapshot(self):
        return dict(automatic_enabled=gc.isenabled(), collections=self.count,
            pause_ms=self.pause_ns/1e6, events=list(self.events),
            startup_ms=self.startup_ms, startup_collected=self.startup_collected)

    def close(self):
        if not self.active: return
        gc.callbacks.remove(self.callback)
        self.active = False
        if self.was_enabled: gc.enable()
