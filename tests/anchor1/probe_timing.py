"""Offline-only wall and scheduler measurements for the two policy processes."""
from pathlib import Path
import time

import numpy as np


def sample(task):
    try:
        cpu, wait, _ = map(int, Path('/proc',str(task),'schedstat').read_text().split())
        # schedstat CPU accounting for the currently running thread may
        # update only on a scheduler tick. Use its own CPU clock directly.
        return (time.thread_time_ns() if task == 'self' else cpu), wait
    except (OSError, ValueError):
        return None


def delta(before, after):
    if before is None or after is None or any(b<a for a,b in zip(before,after)):
        return None
    return dict(cpu_ms=(after[0]-before[0])/1e6, runqueue_ms=(after[1]-before[1])/1e6)


class ProbeTiming:
    def __init__(self, pid, *, profile_decoder=False):
        self.pid = pid
        self.decoder = [] if profile_decoder else None
        self.latencies = []
        self.slowest = None

    def step(self, pipeline, state, now, action):
        # The single-threaded native policy blocks on stdin between ticks.
        # Sample outside the measured window. No probes run in live control.
        parent, child = sample('self'), sample(self.pid)
        start = time.monotonic_ns()
        output = pipeline.step(state, now)
        wall = (time.monotonic_ns()-start)/1e6
        if self.slowest is None or wall > self.slowest['wall_ms']:
            self.slowest = dict(tick=len(self.latencies), action=action, wall_ms=wall,
                                adapter=delta(parent,sample('self')),
                                policy=delta(child,sample(self.pid)))
        if self.decoder is not None:
            policy = pipeline.policy
            trace = policy.trace.snapshot(policy.tick-1) if policy.trace else None
            stages = {row['stage']:row['wall_ms'] for row in (trace or {}).get('stages', [])}
            keys = ('decoder_input_copy','decoder_enqueue','decoder_output_copy','decoder_stream_sync')
            if not all(k in stages for k in keys):
                raise RuntimeError('Missing decoder trace for this tick')
            self.decoder.append(dict(enqueue=stages['decoder_enqueue'], sync=stages['decoder_stream_sync'],
                                     total=sum(stages[k] for k in keys)))
        self.latencies.append(wall)
        return output

    def protected_step(self, step, *args, **kwargs):
        """Preserve the runner deadline and attach counters only on timeout."""
        parent, child = sample('self'), sample(self.pid)
        start = time.monotonic_ns()
        try:
            return step(*args, **kwargs)
        except TimeoutError as exc:
            import json
            details = dict(wall_ms=(time.monotonic_ns()-start)/1e6,
                           adapter=delta(parent,sample('self')),
                           policy=delta(child,sample(self.pid)))
            raise TimeoutError(str(exc)+' '+json.dumps(details)) from exc

    def report(self):
        values = np.asarray(self.latencies)
        misses = int(np.count_nonzero(values >= 40))
        result = dict(passed=not misses, ticks=len(values), deadline_exceedances=misses,
                    cycle_ms=20, cycle_overruns=int(np.count_nonzero(values > 20)),
                    runtime_deadline_ms=40, slowest=self.slowest,
                    latency_ms=dict(p50=float(np.percentile(values,50)),
                                    p95=float(np.percentile(values,95)),
                                    maximum=float(values.max())))
        if self.decoder:
            result['decoder_ms'] = {}
            for key in self.decoder[0]:
                v = [row[key] for row in self.decoder]
                result['decoder_ms'][key] = dict(p50=float(np.median(v)), p99=float(np.percentile(v,99)),
                                                 maximum=max(v), tick=int(np.argmax(v)))
        return result
