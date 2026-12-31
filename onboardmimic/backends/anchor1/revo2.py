"""BrainCo Revo2 binary end effector driver."""
import asyncio
import fcntl
import json
from contextlib import contextmanager
import re
from pathlib import Path


def configuration(path):
    config = json.loads(Path(path).read_text())
    if not isinstance(config, dict) or not config or set(config)-{'left', 'right'}:
        raise ValueError('Expected left and/or right')
    for side, item in config.items():
        if (not isinstance(item, dict) or set(item) != {'port', 'serial'}
                or not isinstance(item['port'], str) or not item['port'].startswith('/dev/')
                or not isinstance(item['serial'], str) or len(item['serial'].strip()) < 8):
            raise ValueError('Invalid Revo2 configuration')
    for key in ('port', 'serial'):
        if len({x[key] for x in config.values()}) != len(config):
            raise ValueError('Duplicate hand')
    return config


def target(previous, closed, age, dt):
    # OpenLambda BinaryGrasp, FOLLOW_RATE_PER_S=1 in STARK units.
    desired = ([1000]+[500 if age < .3 else 1000]*5) if closed else [0]*6
    step = round(1000*max(0., min(dt, .05)))
    return [a+max(-step, min(step, b-a)) for a,b in zip(previous, desired)]


def complete(sent, closed, age):
    return sent == [1000 if closed else 0]*6 and (not closed or age >= .3)


@contextmanager
def session(path):
    config = configuration(path)
    with open('/tmp/openlambda-pico-hands.lock','a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        import bc_stark_sdk.main_mod as sdk
        yield {side: Device(sdk, side, **item) for side, item in config.items()}


class Device:
    def __init__(self, sdk, side, port, serial):
        self.sdk, self.port, self.serial = sdk, port, serial
        self.sid = 126 if side == 'left' else 127
        self.client = None

    async def open(self):
        self.client = await asyncio.wait_for(
            self.sdk.modbus_open(self.port, self.sdk.Baudrate.Baud460800), 3)
        info = await asyncio.wait_for(self.client.get_device_info(self.sid), 1)
        if self.serial not in re.findall(r'[A-Za-z0-9_-]+', info.description):
            raise ValueError('Serial mismatch')

    async def read(self):
        x = await self.client.get_motor_status(self.sid)
        values = {k: list(map(int, getattr(x,k))) for k in ('positions','speeds','currents','states')}
        if any(len(v)!=6 for v in values.values()) or any(not 0<=p<=1000 for p in values['positions']):
            raise ValueError('Invalid hand feedback')
        return values['positions']

    async def write(self, positions):
        await self.client.set_finger_positions_and_durations(self.sid, positions, [150]*6)

    def close(self):
        if self.client is not None:
            self.sdk.modbus_close(self.client)
