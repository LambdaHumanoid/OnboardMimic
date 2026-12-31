"""Use native LowState IMU measurements.

SONIC's secondary IMU is a different measurement frame. Never substitute it
when the model-native LowState IMU is missing or invalid.
"""
import math


def policy_imu(body):
    imu = body.get('imu_state')
    if not isinstance(imu, dict):
        raise ValueError('Reference controller requires the LowState IMU')
    for key, length in (('quaternion', 4), ('gyroscope', 3)):
        values = imu.get(key)
        if (not isinstance(values, (list, tuple)) or len(values) != length
                or not all(type(v) in (int, float) and math.isfinite(v) for v in values)):
            raise ValueError('Invalid LowState IMU '+key)
    if not .9 < sum(v*v for v in imu['quaternion']) < 1.1:
        raise ValueError('Invalid LowState IMU quaternion norm')
    return imu
