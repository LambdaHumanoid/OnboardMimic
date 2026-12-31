"""Cyclic GC boundaries for the single physical OM runtime in this process."""
import gc
import logging
import os
from pathlib import Path
import time


def rss_bytes():
    try:
        return int(Path('/proc/self/statm').read_text().split()[1]) * os.sysconf('SC_PAGE_SIZE')
    except (OSError, IndexError, ValueError):
        return None


class RuntimeGC:
    def __init__(self, event):
        self.event = event
        self.active = False
        self.baseline = None
        self.last_sample = 0.

    def _report(self, stage, **fields):
        rss = rss_bytes()
        if stage == 'prepare':
            self.baseline = rss
        try:
            self.event('runtime_gc', stage=stage, rss_bytes=rss,
                       initial_rss_bytes=self.baseline, automatic=gc.isenabled(),
                       collections=[s['collections'] for s in gc.get_stats()], **fields)
        except Exception:
            logging.getLogger('runtime_audit').exception('GC diagnostics unavailable')

    def _collect(self):
        start = time.monotonic_ns()
        collected = gc.collect()
        return dict(collected=collected, duration_ms=(time.monotonic_ns()-start)/1e6)

    def begin(self):
        # Lifecycle lock held. A fast restart may share the previous window.
        if self.active:
            return
        self.was_enabled = gc.isenabled()
        gc.disable()
        try:
            self.last_sample = time.monotonic()
            self._report('prepare', **self._collect())
            self.active = True
        except BaseException:
            self.restore()
            raise

    def restore(self):
        self.active = False
        if self.was_enabled:
            gc.enable()

    def poll(self, gateway):
        # Existing monitor only. Never collect in halt(), the writer or a
        # feedback callback. Serialize the entire idle scan with the next start.
        if not self.active:
            return
        now = time.monotonic()
        if now-self.last_sample >= 60:
            self.last_sample = now
            self._report('monitor', phase=gateway.phase)
        if gateway.phase not in ('stopped', 'error') or not gateway.lock.acquire(False):
            return
        try:
            if gateway.phase not in ('stopped', 'error') or gateway.alive():
                return
            bridge = gateway.protection_executor
            if bridge:
                status = bridge.snapshot()
                if (not status.get('fresh') or status.get('error') or
                        status.get('watching') or status.get('armed') or
                        status.get('phase') not in (0, 2, 3)):
                    return
            try:
                result = self._collect()
            finally:
                self.restore()
            self._report('idle', **result)
        finally:
            gateway.lock.release()
