"""Timeout-only snapshot of the private Anchor policy trace (anchor_tick_trace.hpp)."""
import mmap
import os
import struct
import time


STAGES = {1: 'parse_request', 2: 'prepare_observations', 3: 'serialize_result',
          4: 'write_stdout', 5: 'response_flushed'}
for base, network in ((10, 'encoder'), (20, 'decoder')):
    for offset, stage in enumerate(('input_copy', 'enqueue', 'output_copy', 'stream_sync', 'postprocess')):
        STAGES[base + offset] = network + '_' + stage


class InferenceTrace:
    def __init__(self):
        self.fd = self.data = self.sched = None
        self.start = self.sent = self.before = None
        try:
            self.fd = os.memfd_create('om-anchor-timing')
            os.ftruncate(self.fd, 4096)
            self.data = mmap.mmap(self.fd, 4096)
            self.data[:] = bytes(4096)
        except (AttributeError, OSError):
            self.close()

    def bind(self, pid):
        try:
            self.sched = os.open('/proc/%d/schedstat' % pid, os.O_RDONLY)
        except OSError:
            pass

    def counters(self):
        if self.sched is not None:
            try:
                cpu, wait, slices = map(int, os.pread(self.sched, 128, 0).split())
                return cpu, wait, slices
            except (ValueError, OSError):
                pass

    def begin(self):
        self.before = self.counters()
        self.start = time.monotonic_ns()

    def snapshot(self, tick):
        now = time.monotonic_ns()
        after = self.counters()
        if self.start is None:
            return None
        report = dict(tick=tick, elapsed_ms=(now-self.start)/1e6,
                      stdin_write_ms=(self.sent-self.start)/1e6, stages=[])
        if self.before and after and all(a >= b for a,b in zip(after,self.before)):
            report.update(child_cpu_ms=(after[0]-self.before[0])/1e6,
                          child_runqueue_ms=(after[1]-self.before[1])/1e6,
                          child_slices=after[2]-self.before[2])
        if self.data is None:
            return report
        marks = []
        for offset in range(0, 32*32, 32):
            # The child cannot start the next request before the parent sends it.
            if struct.unpack_from('=Q', self.data, offset)[0] != tick+1:
                break
            stage, wall, cpu = struct.unpack_from('=QQQ', self.data, offset+8)
            if not self.start <= wall <= now or (marks and wall < marks[-1][1]):
                break
            marks.append((STAGES.get(stage, 'unknown'), wall, cpu))
        report['last_stage'] = marks[-1][0] if marks else 'no_current_tick_marker'
        for i, (name, wall, cpu) in enumerate(marks):
            following = marks[i+1] if i+1 < len(marks) else None
            report['stages'].append(dict(stage=name, start_ms=(wall-self.start)/1e6,
                wall_ms=((following[1] if following else now)-wall)/1e6,
                cpu_ms=(following[2]-cpu)/1e6 if following else None))
        return report

    def close(self):
        if self.data is not None:
            self.data.close()
            self.data = None
        for key in ('fd', 'sched'):
            fd = getattr(self, key)
            if fd is not None:
                os.close(fd)
                setattr(self, key, None)
