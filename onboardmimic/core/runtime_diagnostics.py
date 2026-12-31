"""Bounded process-local timing evidence; never changes control or GC policy."""
from collections import deque
import gc
import os
from pathlib import Path
import sys
import threading
import time


class TimedControlLock:
    """Keep the original RLock semantics. Only retain slow outer acquisitions."""
    def __init__(self, lock, history):
        self.lock, self.history = lock, history
        self.owner = None
        self.depth = 0

    def acquire(self, *args, **kwargs):
        tid = threading.get_native_id()
        if tid == self.owner:
            self.lock.acquire(*args, **kwargs)
            self.depth += 1
            return True
        previous = self.owner
        requested = time.monotonic_ns()
        if not self.lock.acquire(*args, **kwargs):
            return False
        self.owner, self.depth = tid, 1
        self.start = (requested, time.monotonic_ns(), time.thread_time_ns(),
                      sys._getframe(1).f_code.co_name, previous)
        return True

    __enter__ = acquire

    def release(self):
        tid = threading.get_native_id()
        if self.owner != tid:
            raise RuntimeError('cannot release un-acquired lock')
        self.depth -= 1
        if self.depth:
            self.lock.release()
            return
        requested, acquired, cpu, caller, previous = self.start
        end = time.monotonic_ns()
        self.owner = None
        self.lock.release()
        if max(acquired-requested, end-acquired) >= 2_000_000:
            self.history.append(dict(thread_id=tid, caller=caller, owner_at_request=previous,
                requested_ns=requested, acquired_ns=acquired, released_ns=end,
                wait_ns=acquired-requested, held_ns=end-acquired, cpu_ns=time.thread_time_ns()-cpu))

    def __exit__(self, *args):
        self.release()


class RuntimeDiagnostics:
    def __init__(self):
        self.phases = {}
        self.slow = deque(maxlen=64)
        self.collections = deque(maxlen=32)
        self.scheduling = deque(maxlen=32)
        self.system_samples = deque(maxlen=10)
        self.lock_events = deque(maxlen=32)
        self.voice_events = deque(maxlen=24)
        self.collecting = {}
        self.callback = self._gc
        gc.callbacks.append(self.callback)

    def mark(self, role, stage):
        now, cpu = time.monotonic_ns(), time.thread_time_ns()
        tid = threading.get_native_id()
        previous = self.phases.get(role)
        if previous and previous[0] == tid:
            _, old_stage, began, old_cpu = previous
            if now-began >= 20_000_000 and old_stage not in ('wait', 'poll'):
                self.slow.append((role, old_stage, tid, began, now, cpu-old_cpu))
        self.phases[role] = (tid, stage, now, cpu)

    def _gc(self, phase, info):
        tid = threading.get_native_id()
        if phase == 'start':
            # Function/line only, no locals, tokens, payloads or heap enumeration.
            frames = []
            frame = sys._getframe(1)
            for _ in range(6):
                if frame is None: break
                frames.append((frame.f_code.co_filename, frame.f_code.co_name, frame.f_lineno))
                frame = frame.f_back
            self.collecting[tid] = (time.monotonic_ns(), time.thread_time_ns(),
                                    info['generation'], tuple(frames))
        elif phase == 'stop':
            start = self.collecting.pop(tid, None)
            if start:
                end, cpu = time.monotonic_ns(), time.thread_time_ns()
                if end-start[0] >= 1_000_000:
                    self.collections.append((tid, start[0], end, cpu-start[1], start[2], start[3]))

    def sample_scheduler(self):
        # Called by the existing 100 ms monitor, never by receive/control/GC.
        # These are asynchronous cumulative samples, not exact phase boundaries.
        for role, (tid, stage, began, _) in tuple(self.phases.items()):
            at = time.monotonic_ns()
            try:
                values = tuple(int(v) for v in Path('/proc', str(os.getpid()), 'task',
                                                   str(tid), 'schedstat').read_text().split())
                if len(values) != 3: raise ValueError('Invalid schedstat')
                row = (role, tid, stage, began, at, time.monotonic_ns(), values, '')
            except (OSError, ValueError) as exc:
                row = (role, tid, stage, began, at, time.monotonic_ns(), None, type(exc).__name__)
            self.scheduling.append(row)

    def sample_system(self, gateway):
        # Sampled by the runtime monitor, never the control or policy thread.
        # /proc/pressure is absent on some Jetsons. Keep raw counters so that
        # actual sampling gaps and counter resets remain visible.
        row = dict(start_ns=time.monotonic_ns(), tasks={})
        try:
            for line in Path('/proc/stat').read_text().splitlines():
                key, *values = line.split()
                if key == 'cpu':
                    row['cpu_ticks'] = list(map(int, values[:8]))
                elif key in ('procs_running','procs_blocked','ctxt'):
                    row[key] = int(values[0])
        except (OSError, ValueError, IndexError):
            row['stat_unavailable'] = True
        receiver = getattr(gateway, 'native_consumption', None)
        diagnostics = getattr(receiver, 'diagnostics', {})
        workers = dict(diagnostics.get('worker_pids', {}))
        workers['runner'] = getattr(getattr(gateway,'process',None),'pid',None)
        for name, pid in workers.items():
            if type(pid) is not int or pid <= 0: continue
            try:
                base = Path('/proc', str(pid))
                cpu, wait, slices = map(int, (base/'schedstat').read_text().split())
                task = dict(pid=pid, cpu_ns=cpu, runqueue_ns=wait, slices=slices)
                row['tasks'][name] = task
                if name == 'audit':
                    for line in (base/'io').read_text().splitlines():
                        key, value = line.split(':')
                        if key in ('write_bytes','syscw'): task[key] = int(value)
            except (OSError, ValueError): continue
        row['end_ns'] = time.monotonic_ns()
        self.system_samples.append(row)

    def snapshot(self):
        return dict(clock='same_host_monotonic_ns', sampled_ns=time.monotonic_ns(),
            control_lock=list(self.lock_events), operation_voice=list(self.voice_events),
            gil_switch_interval_s=sys.getswitchinterval(),
            system_samples=list(self.system_samples),
            automatic_gc_enabled=gc.isenabled(), gc_counts=gc.get_count(),
            phases={role:dict(thread_id=tid,stage=stage,since_ns=at,thread_cpu_ns=cpu)
                    for role,(tid,stage,at,cpu) in tuple(self.phases.items())},
            slow_phases=[dict(role=role,stage=stage,thread_id=tid,start_ns=a,end_ns=b,
                              thread_cpu_ns=cpu) for role,stage,tid,a,b,cpu in tuple(self.slow)],
            gc_events=[dict(thread_id=tid,start_ns=a,end_ns=b,thread_cpu_ns=cpu,
                            generation=g,trigger_stack=stack)
                       for tid,a,b,cpu,g,stack in tuple(self.collections)],
            scheduler=[dict(role=role,thread_id=tid,stage=stage,stage_since_ns=began,
                            sample_start_ns=a,sample_end_ns=b,counters=values,error=error)
                       for role,tid,stage,began,a,b,values,error in tuple(self.scheduling)])

    def close(self):
        if self.callback in gc.callbacks: gc.callbacks.remove(self.callback)
