"""SONIC Planner/Pose semantics; OM retains mode authority and safety gates."""
def prepare(g, mode):
    if mode != 'pose':
        return
    if not g.pose_reader or not g.pose_reader.snapshot()['ready']:
        raise ValueError('人体追踪姿态尚未就绪')
    if not g.policy_feedback or g.clock()-g.policy_feedback[0] > .5:
        raise ValueError('控制器 模式反馈未就绪')
    if not g.pose_reader.snapshot()['ready']:
        raise ValueError('检查期间人体追踪数据已过期')
    check = g.pose_reader.snapshot()
    if not check.get('pose_admission_ready', False):
        raise ValueError(check.get('consistency', {}).get('reason', '人体姿态一致性检查未通过'))
    g.pose_reader.freeze_reference()


def failure(g, now):
    if g.input_mode != 'pose':
        return None
    if not g.pose_reader or not g.pose_reader.snapshot()['ready']:
        return '人体追踪断流，已请求返回 Planner；需手动重新进入 Pose'
    if not g.mode_pending and (not g.policy_feedback or now-g.policy_feedback[0] > .5 or
            g.policy_feedback[1].get('mode') != 'pose' or g.policy_feedback[1].get('playing') is not True):
        return '控制器 Pose 状态失效，返回 Planner'
    return None


def command_tick(g, t, now):
    if g.input_mode != 'planner':
        g.last_packet = None
        g.still_since = None
        return
    mode, movement, facing, speed = g.lease.sample(now)
    still = (t['upright'] and t['max_speed_rad_s'] < .6 and not g.lease.move and not g.lease.turn)
    g.still_since = (now if g.still_since is None else g.still_since) if still else None
    g.last_packet = dict(mode=mode, movement_direction=movement, facing_direction=facing, speed=speed)
