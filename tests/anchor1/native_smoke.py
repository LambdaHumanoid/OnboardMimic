"""Actual native policy + OM adapter on synthetic measured state, no motor output.
Run with a verified OM_ANCHOR_CONFIG. Not physics or hardware acceptance.
"""
import argparse
import json
import time
import numpy as np
from onboardmimic.backends.anchor1.pipeline import Pipeline
from onboardmimic.backends.anchor1.policy import Policy
from onboardmimic.backends.anchor1.kinematics import Kinematics
from tests.anchor1.probe_timing import ProbeTiming

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--paced', action='store_true', help='Pace SkyDive at 50 Hz instead of the installation stress test')
parser.add_argument('--profile-decoder', action='store_true', help='Summarize TensorRT stages outside the measured step')
args = parser.parse_args()
# Numerical-only test budget; physical runner retains the 40 ms default.
pipeline=Pipeline(policy=Policy(response_timeout=2.))
state=dict(q=pipeline.stand[7:].copy(),dq=np.zeros(29),quaternion=np.array([1.,0,0,0]),gyro=np.zeros(3))
pose=np.array([[0,0,.8],[.2,.2,1.],[.2,-.2,1.],[0,.1,.08],[0,-.1,.08]])
orientations=np.tile([1.,0,0,0],(5,5,1))
timing=ProbeTiming(pipeline.policy.process.pid, profile_decoder=args.profile_decoder)
try:
    fk=Kinematics()
    # Native FK is an independent oracle for transition FK mapping and geometry.
    for angle in (0.,.07,-.04):
        measured=dict(state,q=state['q']+angle*np.linspace(.5,1.5,29),
                      quaternion=np.array([np.cos(angle),0,0,np.sin(angle)]))
        result=pipeline.policy.step(measured,np.tile(pose,(5,1,1)),orientations,True)
        positions,_=fk(measured)
        np.testing.assert_allclose(positions,np.asarray(result['robot_positions']),atol=1e-6)
    modes=[]
    for i in range(150):
        now=time.monotonic()
        if 30<=i<100:
            packet=dict(schema='om.anchor.sparse.v1',calibrated=True,positions=np.tile(pose,(5,1,1)).tolist(),
                        orientations=orientations.tolist(),source_timestamp_ns=i+1,source_age_ms=0.)
            pipeline.ingest(packet,now)
            if i==30:pipeline.enter_pose(now)
        if i==100:pipeline.return_standing(now,'synthetic source loss')
        start=time.monotonic()
        result,status=timing.step(pipeline,state,now,pipeline.mode)
        assert np.isfinite(result.q_target).all()
        modes.append(status['mode'])
        time.sleep(max(0,.02-(time.monotonic()-start)))
    assert modes[29]=='planner' and modes[30]=='pose' and modes[100]=='planner'
    assert pipeline.requires_reentry
    from onboardmimic.backends.anchor1.skydive import next_command
    pipeline.enter_page(state, 0.)
    page_ticks = 0
    actions = (['hold','left_forward','left_grasp'] + ['left_roll_out']*5
               + ['left_roll_in']*10 + ['right_roll_in','home','walk_forward',
                                        'turn_right','waist_down','waist_reset',
                                        'step_medium','walk_left','walk_right',
                                        'stride_forward','stride_backward'])
    for action in actions:
        pipeline.page_command = next_command(pipeline.page_command, action)
        for tick in range(160):
            if action.startswith('stride_'):
                if action == 'stride_backward' and tick >= 32:
                    pipeline.page_command.update(held_at=None)
                elif tick%4 == 0:
                    pipeline.page_command.update(held_at=page_ticks*.02,pulse=tick//4)
            # Optional cadence comparison. Installation keeps the original
            # back-to-back SkyDive workload and the same deadline.
            start=time.monotonic()
            result, status = timing.step(pipeline,state,page_ticks*.02,action)
            page_ticks += 1
            assert status['page_index'] == pipeline.page_command['index']
            if args.paced:
                time.sleep(max(0,.02-(time.monotonic()-start)))
            if status['transition_complete']:
                break
        else:
            raise AssertionError(action)
        if action == 'stride_forward':
            assert tick+1 == 4+132 and status['page_motion']['swing'] == 6
        if action == 'stride_backward':
            assert tick+1 == 4+66 and status['page_motion']['swing'] == 3
    pipeline.return_standing(page_ticks*.02)
    result,status=timing.step(pipeline,state,page_ticks*.02+.6,'return_standing')
    assert status['mode']=='planner'
    print(json.dumps(dict(page_ticks=page_ticks,sky_paced=args.paced,synthetic=True,physical_motion=False,
        fk_oracle_cases=3,**timing.report())))
finally:pipeline.close()
