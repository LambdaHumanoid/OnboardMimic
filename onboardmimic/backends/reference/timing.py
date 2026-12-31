"""Bounded timing evidence with throttled, asynchronous spike reports."""
from collections import deque
import os
import resource
import json
import queue
import threading
import time


class EvidenceWriter:
    """Bounded, throttled diagnostic output, never written by the control thread."""
    def __init__(self):
        self.pending = queue.Queue(maxsize=2)
        self.dropped = 0
        threading.Thread(target=self.run, name='wbc-timing-log', daemon=True).start()

    def submit(self, report):
        try:
            self.pending.put_nowait(dict(report, diagnostic_reports_dropped=self.dropped))
        except queue.Full:
            self.dropped += 1

    def run(self):
        while True:
            report = self.pending.get()
            try:
                print(json.dumps(report, ensure_ascii=False), flush=True)
            except (OSError, ValueError):
                pass


class RunnerTiming:
    def __init__(self, reporter=None, gc_monitor=None):
        self.recent = deque(maxlen=32)
        self.spikes = deque(maxlen=16)
        self.reporter = reporter
        self.last_report = self.last_gap_report = float('-inf')
        self.current = {}
        self.gc_monitor = gc_monitor
        # Open on the inference thread; the descriptor continues to refer to it.
        try:
            self.sched_fd = os.open('/proc/thread-self/schedstat', os.O_RDONLY)
        except OSError:
            self.sched_fd = None

    def scheduler(self):
        if self.sched_fd is None:
            return None
        try:
            values = os.pread(self.sched_fd, 128, 0).split()
            usage = resource.getrusage(resource.RUSAGE_THREAD)
            return (int(values[1]), int(values[2]), usage.ru_nvcsw, usage.ru_nivcsw)
        except (OSError, ValueError, IndexError):
            return None

    def close(self):
        if self.sched_fd is not None:
            os.close(self.sched_fd)
            self.sched_fd = None

    def begin(self, sequence):
        if self.gc_monitor:
            self.gc_start = (self.gc_monitor.count, self.gc_monitor.pause_ns)
        self.sched_start = self.scheduler()
        self.wall, self.cpu = time.monotonic(), time.thread_time()
        self.current = dict(next_sequence=sequence, started_at=self.wall, stages={},
            scheduler_available=self.sched_start is not None)

    def mark(self, stage):
        self.current['stages'][stage] = dict(
            wall_ms=(time.monotonic()-self.wall)*1000,
            cpu_ms=(time.thread_time()-self.cpu)*1000)
        sched = self.scheduler()
        if sched is not None and self.sched_start is not None:
            delta = [a-b for a,b in zip(sched, self.sched_start)]
            self.current['stages'][stage].update(runqueue_ms=delta[0]/1e6,
                scheduled_slices=delta[1], voluntary_switches=delta[2], involuntary_switches=delta[3])
        if self.gc_monitor:
            self.current['stages'][stage].update(
                gc_collections=self.gc_monitor.count-self.gc_start[0],
                gc_pause_ms=(self.gc_monitor.pause_ns-self.gc_start[1])/1e6)

    def inference_gap(self):
        # Use exactly the inference start clock published to Lab. A long
        # wait before command_received is invisible to processing_ms.
        previous = self.recent[-1] if self.recent else {}
        now = self.current.get('inference_started_ns')
        last = previous.get('inference_started_ns')
        if now is None or last is None:
            return False
        gap = now - last
        self.current['inference_gap_ms'] = gap / 1e6
        if gap <= 40_000_000:
            return False
        stages = self.current['stages']
        poll = stages.get('command_available', {})
        transition = stages.get('mode_transition', {})
        transport = self.current.get('transport_timing') or {}
        prior_transport = previous.get('transport_timing') or {}
        detail = dict(previous_sequence=previous['next_sequence'],
                      previous_inference_ns=last,
                      previous_start_to_loop_ms=(self.wall-last/1e9)*1000,
                      requested_sleep_ms=self.current.get('previous_sleep_ms'),
                      wake_late_ms=self.current.get('wake_late_ms'),
                      wake_runqueue_ms=self.current.get('wake_runqueue_ms'),
                      command_poll_wall_ms=poll.get('wall_ms'),
                      command_poll_runqueue_ms=poll.get('runqueue_ms'),
                      pre_inference_runqueue_ms=transition.get('runqueue_ms'),
                      loop_to_inference_ms=(now/1e9-self.wall)*1000)
        if transport.get('pack_started_at') and prior_transport.get('pack_started_at'):
            detail['dispatch_gap_ms'] = (transport['pack_started_at']-prior_transport['pack_started_at'])*1000
        self.current['pre_inference'] = detail
        return True

    def finish(self):
        stages = self.current['stages']
        received, output = stages.get('command_received'), stages.get('output_sent')
        if received and output:
            processing = output['wall_ms']-received['wall_ms']
            age = self.current.get('feedback_age_at_receive_ms', 0)+processing
            if 'feedback_received_at' in self.current:
                age = (self.wall-self.current['feedback_received_at'])*1000+output['wall_ms']
            self.current.update(processing_ms=processing, feedback_age_at_output_ms=age)
            gap = self.inference_gap()
            if gap or processing >= 20 or age >= 40:
                self.spikes.append(self.current)
                # Give gaps their own throttle so an earlier slow inference
                # cannot hide a discontinuity. The log writer stays bounded.
                if gap and self.reporter and self.wall-self.last_gap_report >= 1:
                    self.last_gap_report = self.wall
                    self.reporter(dict(event='reference_inference_gap',
                        current=self.current, previous=self.recent[-1]))
                elif not gap and self.reporter and self.wall-self.last_report >= 5:
                    self.last_report = self.wall
                    self.reporter(dict(event='reference_wbc_timing_spike',
                        current=self.current, recent=list(self.recent)[-8:],
                        gc=self.gc_monitor.snapshot() if self.gc_monitor else None))
        self.recent.append(self.current)

    def check_output_age(self, feedback_at, pipeline, *, inferred):
        checked = time.monotonic()
        age = checked-feedback_at
        if age < .05:
            return
        self.current.update(output_checked_at=checked, feedback_age_at_output_ms=age*1000,
                            feedback_deadline_ms=50.)
        # The policy returned successfully. Its tick already advanced and its
        # shared page still belongs to this response until the next request.
        policy = getattr(pipeline, 'policy', None)
        trace = getattr(policy, 'trace', None)
        if inferred and trace is not None:
            try:
                self.current['inference_trace'] = trace.snapshot(policy.tick-1)
            except Exception as exc:
                self.current['trace_error'] = type(exc).__name__
        raise RuntimeError('Inference output exceeded measured feedback deadline')

    def failure(self, error):
        self.mark('failure')
        if getattr(error, 'inference_trace', None) is not None:
            self.current['inference_trace'] = error.inference_trace
        return dict(event='reference_wbc_failure', error=str(error),
                    current=self.current, recent=list(self.recent), spikes=list(self.spikes),
                    gc=self.gc_monitor.snapshot() if self.gc_monitor else None)
