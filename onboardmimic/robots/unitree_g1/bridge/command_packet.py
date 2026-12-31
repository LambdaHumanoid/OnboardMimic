"""Encode targets for OM's existing protected UDP writer; never publish DDS."""
import math
import struct
from .lowcmd_transport import LowCmdMotor, LowCmdTransportMetadata, LowCmdUdpPacket


def _crc_entry(byte):
    value = byte << 24
    for _ in range(8):
        value = ((value << 1) ^ (0x04c11db7 if value & 0x80000000 else 0)) & 0xffffffff
    return value


_CRC_TABLE = tuple(_crc_entry(byte) for byte in range(256))


def crc(data):
    value = 0xffffffff
    for word, in struct.iter_unpack('<I', data):
        for shift in (24, 16, 8, 0):
            value = ((value << 8) & 0xffffffff) ^ _CRC_TABLE[((value >> 24) ^ (word >> shift)) & 255]
    return value


def encode(q, kp, kd, *, stream, sequence, timestamp_ns, mode_machine):
    if any(len(v) != 29 for v in (q, kp, kd)):
        raise ValueError('Expected 29 SDK-order joint targets and gains')
    if any(not math.isfinite(float(v)) for row in (q, kp, kd) for v in row):
        raise ValueError('Nonfinite motor command')
    if any(v <= 0 for row in (kp, kd) for v in row): raise ValueError('Invalid control gains')
    motors = tuple(LowCmdMotor(1, float(q[i]), 0., 0., float(kp[i]), float(kd[i])) if i < 29
                   else LowCmdMotor(0, 0., 0., 0., 0., 0.) for i in range(35))
    raw = struct.pack('<BB2x', 0, mode_machine)+b''.join(
        struct.pack('<B3x5fI', m.mode, m.q, m.dq, m.tau, m.kp, m.kd, 0) for m in motors)+bytes(16)
    return LowCmdUdpPacket(LowCmdTransportMetadata(stream, sequence, timestamp_ns),
                           0, mode_machine, motors, (0, 0, 0, 0), crc(raw)).encode()
