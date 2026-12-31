"""Binary end effectors for Anchor 1. Only this worker owns motion authorization."""
import asyncio
import os
import threading
import time
from . import skydive


def driver_for(name):
    # Only explicitly registered, trusted drivers. No imports from client input.
    if name == 'revo2':
        from . import revo2
        return revo2
    raise ValueError('Unknown end effector driver')


def create(gateway, stop):
    if not gateway.physical:
        return None
    legacy = os.getenv('OM_REVO2_CONFIG')
    name = os.getenv('OM_END_EFFECTOR', 'revo2' if legacy else 'none')
    if name == 'none':
        return None
    path = os.getenv('OM_END_EFFECTOR_CONFIG', legacy if name == 'revo2' else None)
    pose = os.getenv('OM_END_EFFECTOR_POSE', os.getenv('OM_REVO2_POSE') if name == 'revo2' else None)
    return EndEffectors(gateway, stop, name, path, pose == '1')


class Trigger:
    """One finite movement per edge. Require release after entry or lost feedback."""
    def __init__(self, driver):
        self.driver = driver
        self.reset()

    def reset(self):
        self.context = self.stamp = self.closed = self.previous = None
        self.last = self.seen = self.changed = 0.

    def step(self, sample, epoch, measured, now):
        if not sample or now >= sample["valid_until"]:
            self.reset()
            return
        context = (epoch, sample['session'])
        stamp = sample['stamp']
        if self.context != context or now-self.seen >= .2 or stamp < self.stamp:
            self.reset()
            self.context = context
        if stamp == self.stamp:
            return
        self.stamp, self.seen = stamp, now
        value = sample['trigger']
        if self.closed is None:
            if value <= .4:
                self.closed = False
            return
        closed = value >= .6 if not self.closed else value > .4
        if closed != self.closed:
            self.closed, self.changed = closed, now
            if self.previous is None:
                self.previous, self.last = measured, now-.05
        if self.previous is None:
            return
        sent = self.driver.target(self.previous, closed, now-self.changed, now-self.last)
        self.previous, self.last = sent, now
        if self.driver.complete(sent, closed, now-self.changed):
            self.previous = None
        return sent


class EndEffectors:
    def __init__(self, gateway, stop, name, path, pose_enabled=False):
        self.name, self.path = name, path
        self.g = gateway
        self.stop = stop
        self.pending = {}
        self.pose_enabled = pose_enabled
        self.states = {}
        self.worker = threading.Thread(target=self.run, daemon=True, name='end-effector')

    def status(self):
        now = time.monotonic()
        with self.g.lock:
            return {side: dict(state, ready=not state.get('error') and side not in self.pending
                               and now-state.get('at', -1.) < .2)
                    for side,state in self.states.items()}

    def request(self, epoch, index, side, closed):
        # Called under the gateway lock. Never queue another command.
        if self.stop.is_set() or self.pending or not self.status().get(side, {}).get('ready'):
            raise ValueError('End effector unavailable')
        self.pending[side] = (epoch, index, closed, time.monotonic())

    def run(self):
        try:
            driver = driver_for(self.name)
            with driver.session(self.path) as devices:
                if not devices or set(devices)-set(skydive.SIDES):
                    raise ValueError('Expected left and/or right')
                asyncio.run(self.poll(driver, devices))
        except Exception as exc:
            with self.g.lock:
                self.states = {s: dict(error=type(exc).__name__) for s in skydive.SIDES}
                self.pending.clear()

    async def poll(self, driver, devices):
        await asyncio.gather(*(self.side_loop(driver, side, device)
                               for side, device in devices.items()))

    async def side_loop(self, driver, side, device):
        try:
            await asyncio.wait_for(device.open(), 5)
            state = {}
            trigger = Trigger(driver)
            previous = None
            while not self.stop.is_set():
                start = time.monotonic()
                measured = await asyncio.wait_for(device.read(), .2)
                if measured is None:
                    raise ValueError('Missing end effector feedback')
                with self.g.lock:
                    self.states[side] = state = dict(state, at=start, positions=measured)
                    job = self.pending.get(side)
                    pose_sent = None
                    if (self.pose_enabled and not job and not self.stop.is_set()
                            and self.g.input_mode == "pose" and self.g.pose_reader
                            and skydive.authorized(self.g, "pose")
                            and skydive.feedback(self.g, "pose").get("transition_complete") is True
                            and not skydive.feedback(self.g, "pose").get("requires_reentry")
                            and time.monotonic()-start < .2):
                        sample = self.g.pose_reader.trigger(side)
                        pose_sent = trigger.step(sample, self.g.epoch, measured, time.monotonic())
                    else:
                        trigger.reset()
                    state["trigger_enabled"] = self.pose_enabled
                    state["trigger_ready"] = trigger.closed is not None
                    if job:
                        epoch, index, closed, requested = job
                        now = time.monotonic()
                        if (self.stop.is_set() or self.g.epoch != epoch or not skydive.authorized(self.g)
                                or self.g.page_command['index'] != index or now-start >= .2
                                or now-requested > 3 or (previous is None and now-requested >= .2)
                                or (previous is not None and now-last >= .2)):
                            raise RuntimeError('Hand command interrupted')
                        feedback = skydive.feedback(self.g)
                        if feedback.get('page_index') != index or not feedback.get('transition_complete'):
                            if previous is not None:
                                raise RuntimeError('Runner acknowledgement lost')
                            job = None
                        else:
                            sent = driver.target(previous if previous is not None else measured,
                                          closed, now-requested, .05 if previous is None else now-last)
                if pose_sent is not None:
                    await asyncio.wait_for(device.write(pose_sent), .2)
                if job:
                    await asyncio.wait_for(device.write(sent), .2)
                    previous, last = sent, now
                    if driver.complete(sent, closed, now-requested):
                        with self.g.lock:
                            if self.g.epoch != epoch or not skydive.authorized(self.g):
                                raise RuntimeError('Control changed')
                            self.pending.pop(side)
                            state.update(finished=(epoch,index), requested='grasp' if closed else 'open')
                            previous = None
                await asyncio.sleep(max(.005, .05-(time.monotonic()-start)))
        except Exception as exc:
            with self.g.lock:
                self.pending.pop(side, None)
                self.states[side] = dict(error=type(exc).__name__)
        finally:
            device.close()
