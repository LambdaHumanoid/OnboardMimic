"""Exercise WBC and rolling plans together at 50 Hz on simulated feedback only."""
import json
import time

import numpy as np

from onboardmimic.backends.anchor1.pipeline import Pipeline
from tests.anchor1.probe_timing import ProbeTiming


def run():
    pipeline = Pipeline()
    try:
        if not pipeline.planner:
            raise ValueError('A MotionBricks installation is required')
        state = dict(q=pipeline.stand[7:].copy(),dq=np.zeros(29),gyro=np.zeros(3),
                     quaternion=np.array([1.,0.,0.,0.]))
        timing = ProbeTiming(pipeline.policy.process.pid)
        first = []
        applied = 0
        planning = []
        other = []
        for session,(move,turn) in enumerate([('forward',''),('backward',''),('left',''),
                ('right',''),('','left'),('','right'),('forward','right')],1):
            start = None
            for tick in range(-70,125):
                now = time.monotonic()
                if tick==0:
                    start = now
                pipeline.walk_command = None if tick<0 else dict(
                    session=session,deadline=now+.5,move=move,turn=turn,speed=(.3,.4,.5)[session%3])
                pending = pipeline.planner.pending is not None
                _,status = timing.step(pipeline,state,now,move+'/'+turn)
                # Include both the dispatch and response ticks. This measures
                # overlap with outstanding requests, not kernel execution.
                overlapping = pending or pipeline.planner.pending is not None
                (planning if overlapping else other).append(timing.latencies[-1])
                if status.get('planner_error'):
                    raise RuntimeError(status['planner_error'])
                if status['locomotion_applied']:
                    if tick<0:
                        raise RuntimeError('Walk applied during idle')
                    applied += 1
                    if start is not None:
                        first.append(round((now-start)*1000,1))
                        start = None
                time.sleep(max(0,.02-(time.monotonic()-now)))
            if start is not None:
                raise RuntimeError('No walk output')
        report = timing.report()
        for name, values in [('plan_pending', planning), ('no_plan_pending', other)]:
            if values:
                report[name] = dict(ticks=len(values), over_20_ms=sum(v>20 for v in values),
                                    p95_ms=float(np.percentile(values,95)), max_ms=max(values))
        report.update(first_plan_ms=first,applied_ticks=applied,physical_motion=False)
        print(json.dumps(report),flush=True)
        if not report['passed']:
            raise RuntimeError('Control deadline exceeded')
    finally:
        pipeline.close()


if __name__=='__main__':
    run()
