"""SkyDive references, using measured positions in heading coordinates."""
import json
import math
import unittest

import numpy as np

from onboardmimic.backends.anchor1.kinematics import rotation, wxyz
from onboardmimic.backends.anchor1.page_motion import PageMotion, StepEstimate, z_rotation
from onboardmimic.backends.anchor1.skydive import next_command


def page_at(heading=0.):
    frame = z_rotation(heading)
    points = frame.apply([[0.,0.,0.], [.10,.22,-.02], [.10,-.22,-.02],
                          [.03,.1,-.78], [.03,-.1,-.78]])
    quats = np.tile(wxyz(frame), (5, 1))
    return PageMotion({}, lambda _: (points, quats))


def apply_action(page, action, now=0.):
    command = next_command(page.command, action)
    for i in range(250):
        page.sample(command, now+i*.02)
        if not page.plan:
            return page.window[-1]
    raise AssertionError('motion did not finish')


class PageTest(unittest.TestCase):
    def test_native_stand_on_reset_and_measured_restart(self):
        from unittest.mock import Mock
        from onboardmimic.backends.anchor1.pipeline import Pipeline
        policy = Mock()
        policy.step.return_value = dict(q_target=np.zeros(29), tick=1)
        fk = Mock(return_value=page_at().rest)
        p = Pipeline(policy=policy, fk=fk)
        p.enter_page({}, 0.)
        now = 1.

        def run(action):
            nonlocal now
            p.page_command = next_command(p.page_command, action)
            flags = []
            for _ in range(240):
                now += .02
                _, info = p.step({}, now)
                self.assertEqual(info['mode'], 'skydive')
                self.assertEqual(info['page_index'], p.page_command['index'])
                flags.append(policy.step.call_args[0][-1])
                if info['transition_complete']:
                    return flags
            self.fail(action)

        run('left_up')
        self.assertFalse(any(run('waist_reset')))
        home = run('home')
        self.assertFalse(home[0])
        self.assertEqual(sum(home), 11)
        for action in ('waist_reset','hold','left_grasp','step_medium'):
            self.assertTrue(all(run(action)))
        fk.return_value = page_at(.6).rest
        self.assertFalse(any(run('walk_forward')))
        self.assertAlmostEqual(p.page.heading, .6)
        self.assertEqual(p.page.command['profile'], 'medium')
        run('home')
        self.assertFalse(any(run('left_up')))
        self.assertEqual(fk.call_count, 3)

    def test_workspace_and_hand_roll_in_heading_frame(self):
        frame = z_rotation(1.1)
        page = page_at(1.1)
        offsets = [.32,0,0,.3]+[0.]*8
        p,q = page.target(offsets)
        local = frame.inv().apply(p-p[0])
        self.assertLessEqual(np.linalg.norm(local[1]-[0.,.14,.29]), .5200001)
        self.assertGreater(local[1,0], .4)
        self.assertGreater(local[1,2], .015)
        np.testing.assert_allclose(local[2], [.10,-.22,-.02], atol=1e-10)
        np.testing.assert_allclose(p[3:], page.rest[0][3:], atol=1e-10)
        np.testing.assert_allclose(frame.inv().apply(p[0]), [-.015,0.,0.], atol=1e-10)
        np.testing.assert_allclose((frame.inv()*rotation(q[0])).as_rotvec(),
                                   [0.,-.03,0.], atol=1e-10)
        base = page.target([.32,0,0,0]+[0.]*8)[1]
        pitch = (frame.inv()*rotation(base[1])).as_euler('ZYX')[1]
        np.testing.assert_allclose((frame.inv()*rotation(q[1])).as_euler('ZYX'),
                                   [0., pitch*(1.-(.3/(math.pi/2))**2), .3], atol=1e-10)

    def test_ten_click_palm_sweep_mirrors_sides_and_preserves_center(self):
        for side, i, sign in [('left', 1, -1), ('right', 2, 1)]:
            for profile in ('fine', 'medium', 'large'):
                page = page_at(2.9)
                apply_action(page, 'step_'+profile)
                for _ in range(4):
                    _,center = apply_action(page, side+'_forward')
                for _ in range(5):
                    _,q = apply_action(page, side+'_roll_out')
                with self.assertRaises(ValueError):
                    next_command(page.command, side+'_roll_out')
                normal = [0.,sign,0.]
                z = rotation(q[i]).apply(normal)[2]
                self.assertAlmostEqual(z, -1.)
                for count in range(1,11):
                    _,q = apply_action(page, side+'_roll_in')
                    after = rotation(q[i]).apply(normal)[2]
                    self.assertGreater(after, z)
                    z = after
                    if count == 5:
                        np.testing.assert_allclose(q, center, atol=1e-10)
                self.assertAlmostEqual(z, 1.)
                with self.assertRaises(ValueError):
                    next_command(page.command, side+'_roll_in')

    def test_wrist_trim_is_local_fresh_bounded_and_blends_out_on_reset(self):
        page = page_at(.43)
        points = page.rest[0]
        page.observe(points, 0.)
        now = 0.
        shift = points.copy()
        shift[1, 0] -= .1
        for _ in range(5):
            cmd = next_command(page.command, 'left_roll_in')
            for tick in range(30):
                now += .02
                before = page.window[-1][0]
                history = page.sample(cmd, now)[0]
                np.testing.assert_array_equal(history[-2], before)
                np.testing.assert_allclose(history[-1,2:], points[2:], atol=1e-10)
                self.assertLessEqual(np.linalg.norm(history[-1,1]-before[1]), .0018001)
                self.assertLessEqual(np.linalg.norm(history[-1,1]-points[1]), .055001)
                page.observe(shift, now)
        self.assertAlmostEqual(history[-1,1,0]-points[1,0], .055)
        held = history[-1].copy()
        for op in ('hold','step_large','left_grasp','right_roll_in'):
            np.testing.assert_allclose(apply_action(page, op)[0], held, atol=1e-10)
        cmd = next_command(page.command, 'left_roll_out')
        for sample in (shift, None, np.full_like(shift,np.nan)):
            page.observe(sample, now)
            now += .1
            np.testing.assert_allclose(page.sample(cmd, now)[0][-1], held, atol=1e-10)
        while page.plan:
            page.sample(cmd, now)
        start = page.window[-1]
        cmd = next_command(page.command, 'home')
        p,q = page.sample(cmd, now)
        self.assertGreater(page.plan[0][2], 50)
        self.assertLess(np.linalg.norm(p[-1,1]-start[0][1]), .001)
        while page.plan:
            p,q = page.sample(cmd, now)
        np.testing.assert_allclose(p[-1], points, atol=1e-10)
        np.testing.assert_allclose(q[-1], page.rest[1], atol=1e-10)
        self.assertFalse(page.roll_anchors)

    def test_forward_posture_compensation_fades_per_wrist(self):
        page = page_at()
        for left, right, load in ((0.,0.,1.), (.105,0.,.75), (.24,0.,.5), (.24,.24,0.)):
            p,q = page.target([.24,0,left,0,.24,0,right,0]+[0.]*4)
            np.testing.assert_allclose(p[0], [-.03*load,0.,0.])
            np.testing.assert_allclose(rotation(q[0]).as_rotvec(), [0.,-.06*load,0.])
            np.testing.assert_allclose(p[3:], page.rest[0][3:])

    def test_swing_timing_keeps_support_and_returns_pelvis_over_feet(self):
        for action, lead in (('walk_left',3), ('walk_right',4), ('walk_forward',3)):
            page = page_at(.8)
            apply_action(page, 'step_medium')
            for _ in range(8):
                for arm in ('left', 'right'):
                    apply_action(page, arm+'_forward')
            start = page.window[-1][0]
            cmd = next_command(page.command, action)
            frames = [page.sample(cmd, i*.02)[0][-1] for i in range(44)]
            self.assertFalse(page.plan)
            delta = frames[-1][0]-start[0]
            self.assertLessEqual(np.linalg.norm(delta), .100001)
            np.testing.assert_allclose(frames[-1]-start, np.tile(delta, (5,1)), atol=1e-10)
            trail = 7-lead
            for i, pose in enumerate(frames):
                switch = 22 if action == 'walk_forward' else 20
                foot = trail if i < switch else lead
                fixed = start if i < switch else frames[-1]
                np.testing.assert_allclose(pose[foot], fixed[foot], atol=1e-10)
                np.testing.assert_allclose(pose[1:3]-pose[0], start[1:3]-start[0], atol=1e-10)
                self.assertLessEqual(abs(pose[0,2]-start[0,2]), .002)
            for foot in (lead,trail):
                path = np.array(frames)[:,foot]-start[foot]
                i = path[:,2].argmax()
                self.assertGreater(path[i,2], .062)
                self.assertLessEqual(path[i,2], .067001)
                # No horizontal stop at the top of either swing.
                for velocity in np.diff(path[i-1:i+2], axis=0):
                    self.assertGreater(velocity@delta/np.linalg.norm(delta), .003)
            if action != 'walk_forward':
                np.testing.assert_allclose(frames[37], frames[-1], atol=1e-10)

    def test_landing_correction_fades_with_lift_after_turn(self):
        for profile in ('fine','medium','large'):
            for steps,load in ((0,1.), (3,1.-.12/.21), (6,0.)):
                page = page_at(.37)
                apply_action(page, 'turn_right')
                apply_action(page, 'step_medium')
                for arm in ('left','right'):
                    for _ in range(6):
                        apply_action(page, arm+'_forward')
                    for _ in range(steps):
                        apply_action(page, arm+'_up')
                apply_action(page, 'step_'+profile)
                start = page.window[-1][0]
                cmd = next_command(page.command, 'walk_left')
                poses = [page.sample(cmd)[0][-1] for _ in range(44)]
                frame = z_rotation(-page.heading-page.turn)
                self.assertFalse(page.plan)
                delta = frame.apply(poses[-1][0]-start[0])
                self.assertLessEqual(np.linalg.norm(delta), .100001)
                if profile == 'fine':
                    self.assertAlmostEqual(delta[1], .04*1.14*(1.+.32*load))
                    mid = frame.apply(poses[19][0]-start[0])
                    np.testing.assert_allclose(mid, delta*.65, atol=1e-10)
                else:
                    # Weight transfer through the original knots is mixed
                    # with the continuous curve. Braking ends at touchdown.
                    self.assertAlmostEqual(page.sidestep.low, load)
                    self.assertGreater(frame.apply(poses[28][0]-poses[33][0])[1], .003)
                    np.testing.assert_allclose(poses[37], poses[-1], atol=1e-10)
                    continue
                for i in range(9):
                    u = (i+1)/9
                    w = .5-.5*math.cos(math.pi*u)
                    normal = (1.-w)*poses[28][0]+w*poses[37][0]
                    expected = -.012*load*math.sin(math.pi*u)**2
                    np.testing.assert_allclose(frame.apply(poses[29+i][0]-normal),
                                               [0.,expected,0.], atol=1e-10)

    def test_lift_without_reach_keeps_pelvis_and_releases_on_home(self):
        page = page_at(.7)
        apply_action(page, 'step_medium')
        for _ in range(6):
            p,q = apply_action(page, 'left_up')
        np.testing.assert_allclose(p[0], page.rest[0][0])
        np.testing.assert_allclose(p[2:], page.rest[0][2:], atol=1e-10)
        angle = (rotation(page.rest[1][1]).inv()*rotation(q[1])).as_rotvec()
        self.assertLess(angle[1], -.5)
        self.assertLessEqual(np.linalg.norm(angle), 1.051)
        relative = p[1]-p[0]
        walked, _ = apply_action(page, 'walk_left')
        np.testing.assert_allclose(walked[1]-walked[0], relative)
        reset, _ = apply_action(page, 'home')
        np.testing.assert_allclose(reset-page.translation, page.rest[0], atol=1e-10)

    def test_neutral_and_lead_do_not_depend_on_auxiliary_clicks(self):
        page = page_at(math.pi/2)
        apply_action(page, 'hold')
        for expected in (3, 4):
            command = next_command(page.command, 'walk_forward')
            page.sample(command)
            self.assertGreater(page.window[-1][0][expected,2], -.78)
            while page.plan:
                page.sample(command)
            apply_action(page, 'hold')
        np.testing.assert_allclose(page.translation, [0.,2*.08,0.], atol=1e-10)

    def test_profile_bounds_and_no_scheduled_extra_step(self):
        for profile in ('fine', 'medium', 'large'):
            for side in ('left', 'right', 'forward', 'backward'):
                page = page_at()
                for _ in range(4):
                    for arm in ('left', 'right'):
                        apply_action(page, arm+'_up')
                apply_action(page, 'step_'+profile)
                final = apply_action(page, 'walk_'+side)
                self.assertLessEqual(np.linalg.norm(page.translation), .100001)
                for _ in range(60):
                    page.sample(page.command)
                self.assertFalse(page.plan)
                np.testing.assert_allclose(page.window[-1][0], final[0])

    def test_feedback_is_a_bounded_one_step_trim(self):
        def repeat(pause, intervening=None, missing=False):
            page = page_at()
            apply_action(page, 'step_medium')
            for arm in ('left', 'right'):
                for _ in range(6):
                    apply_action(page, arm+'_up')
            cmd = next_command(page.command, 'walk_left')
            for i in range(44):
                page.sample(cmd, i*.02)
                p = page.rest[0].copy()
                # Both feet travel 4 cm in two distinct swings.
                foot = 3 if i<22 else 4
                p[foot,2] += .02
                if i>=22:
                    p[3,1] += .04
                p[foot,1] += .04*(i%22)/21
                page.observe(None if missing and i==5 else p, i*.02)
            summary = json.loads(json.dumps(page.motion_status()))
            if missing:
                self.assertIsNone(summary['estimated_xy_m'])
            else:
                np.testing.assert_allclose(summary['estimated_xy_m'], [0.,.04])
            if intervening:
                apply_action(page, intervening)
            apply_action(page, 'walk_left', now=.86+pause)
            return page.motion_status()['reference_xy_m'][1]-summary['reference_xy_m'][1]
        self.assertAlmostEqual(repeat(.1), .08*.08)
        self.assertAlmostEqual(repeat(3.5), 0.)
        self.assertAlmostEqual(repeat(.1, 'hold'), 0.)
        self.assertAlmostEqual(repeat(.1, missing=True), 0.)

    def test_estimate_needs_ordered_swings_and_valid_timing(self):
        for fault in ('both_down', 'wrong_lead', 'gap', 'nonfinite'):
            estimator = StepEstimate(0., 3)
            for i in range(6):
                p = np.zeros((5,3))
                if fault != 'both_down':
                    p[3,2] = (.02 if i<3 else -.02)*(-1 if fault=='wrong_lead' else 1)
                if fault=='nonfinite' and i==3:
                    p[4,0] = np.nan
                estimator.add(p, i*(.1 if fault=='gap' else .02))
            self.assertIsNone(estimator.result())

    def test_held_stride_is_finite_even_if_pointer_keeps_sending(self):
        for direction in ('forward','backward'):
            for profile in ('fine','medium','large'):
                page = page_at(.43)
                apply_action(page, 'step_'+profile)
                cmd = next_command(page.command, 'stride_'+direction)
                start = page.window[-1][0].copy()
                prev = start
                for i in range(132):
                    page.sample(dict(cmd, pulse=i+1, held_at=i/50), i/50)
                    pose = page.window[-1][0]
                    support = 4-(i//22)%2
                    np.testing.assert_allclose(pose[support], prev[support], atol=1e-10)
                    self.assertEqual(bool(page.plan), i < 131)
                    prev = pose
                self.assertLessEqual(np.linalg.norm(page.translation), .300001)
                np.testing.assert_allclose(pose-start, np.tile(page.translation,(5,1)), atol=1e-10)
                for i in range(132,155):
                    page.sample(dict(cmd, pulse=i+1, held_at=i/50), i/50)
                np.testing.assert_array_equal(page.window[-1][0],pose)

    def test_release_latches_until_two_feet_land(self):
        for release in (1,21,22,23,43,44,45,67,87,90,111):
            page = page_at()
            start = page.window[-1][0].copy()
            cmd = next_command(page.command, 'stride_forward')
            for i in range(133):
                # Try to resume on the next tick. A late pulse must not restart.
                page.sample(dict(cmd, pulse=i+1, held_at=None if i==release else i/50), i/50)
                if not page.plan:
                    break
            self.assertEqual(i+1,min(132,22*(1+math.ceil(release/22))))
            np.testing.assert_allclose(page.window[-1][0]-start,np.tile(page.translation,(5,1)),atol=1e-10)
            np.testing.assert_allclose(apply_action(page,'home')[0],start+page.translation,atol=1e-10)

    def test_no_motion_before_hold_and_timeout_closes_at_first_landing(self):
        for confirm in (False,True):
            page = page_at()
            start = page.window[-1][0].copy()
            cmd = next_command(page.command, 'stride_backward')
            page.sample(dict(cmd,pulse=0,held_at=1.),1.)
            self.assertTrue(page.awaiting_hold)
            np.testing.assert_array_equal(page.window[-1][0],start)
            for i in range(50):
                page.sample(dict(cmd,pulse=int(confirm),held_at=1.02),1.02+i/50)
            self.assertFalse(page.awaiting_hold)
            self.assertFalse(page.plan)
            expected = -.08*3/5 if confirm else 0
            self.assertAlmostEqual(page.translation[0],expected)
            np.testing.assert_allclose(page.window[-1][0],start+page.translation,atol=1e-10)
