"""Offline Anchor playback probe. Synthetic feedback, no DDS or motor interface."""
import os
import time
import numpy as np
from onboardmimic.backends.anchor1.pipeline import Pipeline
from onboardmimic.backends.anchor1.policy import Policy


def main():
    os.environ['OM_ANCHOR_TOKEN_REPLAY']='1'
    p=Pipeline(policy=Policy(response_timeout=2.))
    state=dict(q=p.stand[7:].copy(),dq=np.zeros(29),quaternion=np.array([1.,0,0,0]),gyro=np.zeros(3))
    try:
        tokens=[p.step(state,time.monotonic())[0].inference['token'] for _ in range(50)]
        for run,stop in [(1,False),(2,True)]:
            samples=[]
            used=0
            for tick in range(175):
                now=time.monotonic()
                p.token_window=dict(run=run,base=used,total=len(tokens),tokens=tokens[used:used+10],
                                    stop=stop and tick>=62,heartbeat=now)
                result,status=p.step(state,now)
                ms=(time.monotonic()-now)*1000
                data=result.inference
                e=data['replay']
                if e['scheduled_frame']:
                    assert data['token']==tokens[used] and e['frame']==used
                    used+=1
                samples.append(ms)
                if e['phase']=='planner':
                    assert data['decoder_input'][-1]==1
                    break
                assert data['decoder_input'][-1]==0
                time.sleep(max(0.,.02-ms/1000))
            assert e['phase']=='planner' and used==(13 if stop else 50)
            p.token_window=None
            p.step(state,time.monotonic())
            print('operator_stop' if stop else 'completed',used,'p50/p95/max ms',np.percentile(samples,[50,95,100]),flush=True)
            assert max(samples)<40
    finally:
        p.close()


if __name__=='__main__':
    main()
