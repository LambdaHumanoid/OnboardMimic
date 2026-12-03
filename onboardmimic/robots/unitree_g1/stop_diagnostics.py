"""Explain the same measured-feedback decision used by the G1 stop gate."""
import math

JOINT_NAMES = (
    'left_hip_pitch left_hip_roll left_hip_yaw left_knee left_ankle_pitch left_ankle_roll '
    'right_hip_pitch right_hip_roll right_hip_yaw right_knee right_ankle_pitch right_ankle_roll '
    'waist_yaw waist_roll waist_pitch left_shoulder_pitch left_shoulder_roll left_shoulder_yaw '
    'left_elbow left_wrist_roll left_wrist_pitch left_wrist_yaw right_shoulder_pitch '
    'right_shoulder_roll right_shoulder_yaw right_elbow right_wrist_roll right_wrist_pitch right_wrist_yaw'
).split()


def explain(latest, telemetry, now, limit):
    sources = {}
    for topic in ('rt/lowstate', 'rt/secondary_imu'):
        sample = latest.get(topic)
        sources[topic] = dict(present=sample is not None,
            received_monotonic_s=sample[0] if sample else None,
            age_ms=(now-sample[0])*1000 if sample else None)
    body = latest.get('rt/lowstate', (None, {}))[1]
    motors = body.get('motor_state', [])
    joints = [dict(index=i, name=name, **{key: motors[i].get(key)
        if i < len(motors) and isinstance(motors[i], dict) else None
        for key in ('q', 'dq', 'motorstate')}) for i, name in enumerate(JOINT_NAMES)]
    reasons = []
    details = []
    if not telemetry.get('fresh'):
        for topic, source in sources.items():
            if not source['present']:
                reasons.append(dict(code='feedback_missing', source=topic))
                details.append('反馈缺失：' + topic)
            elif not 0 <= source['age_ms'] <= 500:
                reasons.append(dict(code='feedback_stale', source=topic,
                                    age_ms=source['age_ms'], limit_ms=500))
                details.append('反馈过期：%s %.1f ms / 500 ms' % (topic, source['age_ms']))
    elif telemetry.get('valid'):
        for joint in joints:
            if joint['motorstate']:
                reasons.append(dict(code='joint_fault', **joint))
                details.append('关节故障：%s[%d] motorstate=%s' %
                               (joint['name'], joint['index'], joint['motorstate']))
            dq = joint['dq']
            if type(dq) in (int, float) and math.isfinite(dq) and abs(dq) > limit:
                reasons.append(dict(code='joint_overspeed', limit_rad_s=limit, **joint))
                details.append('关节超速：%s[%d] %.3f rad/s，阈值 %.3f rad/s' %
                               (joint['name'], joint['index'], dq, limit))
    if not telemetry.get('valid'):
        for joint in joints:
            for field in ('q', 'dq'):
                value = joint[field]
                if type(value) not in (int, float) or not math.isfinite(value):
                    reasons.append(dict(code='joint_value_invalid', field=field, **joint))
                    details.append('关节数据无效：%s[%d] %s=%s' %
                                   (joint['name'], joint['index'], field, value))
        quaternion = latest.get('rt/secondary_imu', (None, {}))[1].get('quaternion')
        if quaternion is not None:
            finite = (isinstance(quaternion, (list, tuple)) and len(quaternion) == 4
                      and all(type(v) in (int, float) and math.isfinite(v) for v in quaternion))
            norm_squared = sum(v*v for v in quaternion) if finite else None
            if not finite or not .9 < norm_squared < 1.1:
                reasons.append(dict(code='imu_quaternion_invalid', quaternion=quaternion,
                                    norm_squared=norm_squared, valid_norm_squared=[.9, 1.1]))
                details.append('IMU 四元数无效：%s' % quaternion)
    if not reasons:
        reasons.append(dict(code='feedback_invalid'))
        details.append('反馈数据无效：关节数据或 IMU 四元数校验失败')
    return dict(reasons=reasons, joints=joints, sources=sources,
                imu=latest.get('rt/secondary_imu', (None, {}))[1],
                message='；'.join(details[:3]) + ('；更多异常见停机证据' if len(details) > 3 else '') + '；已停止控制并请求保护接管')
