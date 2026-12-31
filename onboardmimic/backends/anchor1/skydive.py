"""Discrete, revision-checked Anchor references. No motor or browser ownership."""
import math

# Active SkyDive only. Entry and standing still require the robot's upright check.
TILT_LIMIT_DEG = 45.


def within_tilt(telemetry):
    angle = telemetry.get('tilt_deg')
    return type(angle) in (float, int) and 0 <= angle < TILT_LIMIT_DEG


# Hand translation (m), footstep (m), turn (deg), waist (rad), height (m).
PROFILES = {'fine': (.02, .04, 6, .05, .03),
            'medium': (.04, .08, 12, .08, .05),
            'large': (.07, .10, 18, .12, .08)}
DIRECTIONS = {'forward': (0, 1), 'backward': (0, -1), 'left': (1, 1),
              'right': (1, -1), 'up': (2, 1), 'down': (2, -1)}
WAIST = {'forward': (0, 1), 'backward': (0, -1), 'left': (1, 1), 'right': (1, -1),
         'roll_left': (2, -1), 'roll_right': (2, 1), 'up': (3, 1), 'down': (3, -1)}
SIDES = ('left', 'right')
STRIDES = ('stride_forward', 'stride_backward')
HOLD_WINDOW = .20
HANDS = {s+'_'+op: (s, op == 'grasp') for s in SIDES for op in ('open', 'grasp')}
ACTIONS = (['step_'+p for p in PROFILES] + ['hold', 'home', 'waist_reset', *STRIDES]
           + ['walk_'+d for d in ('forward', 'backward', 'left', 'right')]
           + ['turn_left', 'turn_right'] + ['waist_'+d for d in WAIST]
           + [s+'_'+d for s in SIDES for d in (*DIRECTIONS, 'roll_in', 'roll_out')])
# Limits apply to cumulative reference offsets, not physical workspace guarantees.
ROLL_LIMIT = math.pi/2
ROLL_STEP = ROLL_LIMIT/5
LIMITS = (.32, .26, .32, ROLL_LIMIT)*2 + (.32, .45, .20, .16)
ROLL_ACTIONS = {side+'_roll_'+op: (i, sign*(1 if i == 2 else -1))
                for i, side in enumerate(SIDES, 1)
                for op, sign in (('in', 1), ('out', -1))}


def next_command(old, action):
    if action not in ACTIONS and action not in HANDS:
        raise ValueError('Unknown SkyDive action')
    profile = old['profile']
    arm, step, turn, waist, height = PROFILES[profile]
    offsets = list(old['offsets'])
    if action.startswith('step_'):
        profile = action[5:]
    elif action == 'home':
        offsets = [0.]*12
    elif action == 'waist_reset':
        offsets[8:] = [0.]*4
    elif action.startswith('waist_'):
        axis, sign = WAIST[action[6:]]
        offsets[8+axis] += sign * (height if axis == 3 else waist)
    elif action not in HANDS and action.startswith(('left_', 'right_')):
        side, op = action.split('_', 1)
        base = 0 if side == 'left' else 4
        if op in DIRECTIONS:
            axis, sign = DIRECTIONS[op]
            offsets[base+axis] += sign*arm
        else:
            offsets[base+3] += ROLL_STEP*ROLL_ACTIONS[action][1]
    if any(abs(x) > limit+1e-8 for x, limit in zip(offsets, LIMITS)) or offsets[11] > .01:
        raise ValueError('参考目标超出范围，请反向调整或复位')
    if action.startswith(('walk_', 'turn_', 'stride_')) and any(abs(x) > .001 for x in offsets[8:]):
        raise ValueError('请先将腰部复位')
    return dict(index=old['index']+1, action=action, profile=profile, offsets=offsets)


def initial():
    return dict(index=0, action='hold', profile='medium', offsets=[0.]*12)


def feedback(g, mode='skydive'):
    if not g.policy_feedback:
        return {}
    at, data = g.policy_feedback
    if (not 0 <= g.clock()-at < .1 or data.get('mode_request_epoch') != g.epoch
            or data.get('mode') != mode or data.get('playing') is not True):
        return {}
    return data


def authorized(g, mode='skydive'):
    if (g.phase != 'active' or g.input_mode != mode or g.mode_pending
            or g.lease.owner or not g.alive() or not g.feedback_ready()):
        return False
    t = g.telemetry()
    if not g.feedback_safe(t) or not within_tilt(t):
        return False
    if g.physical:
        p = g.protection_executor.snapshot() if g.protection_executor else {}
        if not (p.get('fresh') and p.get('armed') and p.get('wbc_pid') == g.process.pid
                and not p.get('estopped') and not p.get('fenced')):
            return False
    return bool(feedback(g, mode))


def held(command, now):
    at = command.get('held_at')
    return type(at) in (int, float) and 0 <= now-at < HOLD_WINDOW


def status(g):
    cmd = getattr(g, 'page_command', None) if g.input_mode == 'skydive' else None
    cmd = cmd or initial()
    data = feedback(g)
    hands = getattr(g, 'hands', None)
    hand_status = hands.status() if hands else {}
    active = authorized(g)
    complete = (data.get('page_index') == cmd['index'] and data.get('transition_complete') is True)
    error = None
    if cmd['action'] in HANDS:
        h = hand_status.get(HANDS[cmd['action']][0], {})
        error = h.get('error')
        complete = complete and (h.get('finished') == (g.epoch, cmd['index']) or bool(h.get('error')))
    ready = bool(active and complete)
    actions = [action for action in ACTIONS if action != 'step_fine']
    for name, (wrist, sign) in ROLL_ACTIONS.items():
        if sign*cmd['offsets'][4*wrist-1]+ROLL_STEP > ROLL_LIMIT+1e-8:
            actions.remove(name)
    revision = g.epoch+'-'+str(cmd['index'])
    closing = data.get('page_index') == cmd['index'] and (data.get('page_motion') or {}).get('closing')
    continuing = active and cmd['action'] in STRIDES and held(cmd, g.clock()) and not complete and not closing
    return dict(revision=revision, profile=cmd['profile'],
                hold_revision=revision+':'+str(cmd['pulse']) if continuing else None,
                action=cmd['action'], action_count=cmd['index'], ready=ready,
                motion=data.get('page_motion') if data.get('page_index') == cmd['index'] else None,
                busy=bool(g.input_mode == 'skydive' and not ready),
                hands=hand_status, offsets=cmd['offsets'], action_error=error,
                actions=actions+[k for k,(side,_) in HANDS.items() if hand_status.get(side,{}).get('ready')])


def submit(g, action, revision):
    s = status(g)
    if action in ('stride_hold', 'stride_end'):
        cmd = g.page_command
        if not cmd or cmd['action'] not in STRIDES:
            raise ValueError('No active stride')
        if action == 'stride_end' and revision == s['revision']:
            g.page_command = dict(cmd, held_at=None)
        elif (action == 'stride_hold' and (s['motion'] or {}).get('closing')
              and revision == s['revision']+':'+str(cmd['pulse'])):
            # A final in-flight pulse can race the last landing. Return the
            # terminal receipt without extending the command.
            g.page_command = dict(cmd, held_at=None)
        elif (action == 'stride_hold' and s['hold_revision'] and revision == s['hold_revision']
              and held(cmd, g.clock()) and feedback(g).get('page_index') == cmd['index']):
            g.page_command = dict(cmd, held_at=g.clock(), pulse=cmd['pulse']+1)
        else:
            raise ValueError('Stride ended or stale hold')
        g._query_cache = None
        return
    if not isinstance(action, str) or action not in s['actions']:
        raise ValueError('动作不可用或灵巧手未连接')
    if revision != s['revision'] or not s['ready']:
        raise ValueError('操作已过期或正在执行，请刷新状态')
    cmd = next_command(g.page_command, action)
    if action in STRIDES:
        cmd.update(held_at=g.clock(), pulse=0)
    if action in HANDS:
        side, closed = HANDS[action]
        g.hands.request(g.epoch, cmd['index'], side, closed)
    g.page_command = cmd
    g._query_cache = None
