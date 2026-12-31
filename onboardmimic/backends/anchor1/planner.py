"""Nonblocking 50 Hz reference consumer for the official CPU MotionBricks planner."""
import json
import math
import os
from pathlib import Path
import select
import subprocess
import numpy as np
from .resources import MODEL, PLANNER_BINARY, PLANNER_MODEL, TRT_PLANNER, TRT_POLICY
from .kinematics import blend, entry_reference

DIRECTIONS = {'forward': (1,0), 'backward': (-1,0), 'left': (0,1), 'right': (0,-1), '': (0,0)}
SPEEDS = (.3,.4,.5)


class Worker:
    def __init__(self, root, binary=PLANNER_BINARY, channel=None):
        if binary == TRT_POLICY and channel is not None:
            self.process = None
            self.reader = channel.makefile('rb',buffering=0)
            self.writer = channel.makefile('wb',buffering=0)
        elif binary in (PLANNER_BINARY,TRT_PLANNER) and channel is None:
            root = Path(root)
            self.process = subprocess.Popen([root/binary, root/PLANNER_MODEL,
                root/'policy'/MODEL/'g1_29dof_validated_v1.xml'], cwd=root,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            self.reader, self.writer = self.process.stdout, self.process.stdin
        else:
            raise ValueError('Unsupported Anchor planner')
        self.buffer = bytearray()
        try:
            out = self.reader
            if not select.select([out],[],[],90)[0]:
                raise TimeoutError('MotionBricks load timeout')
            os.set_blocking(out.fileno(), False)
            os.set_blocking(self.writer.fileno(), False)
            self.tuning = json.loads(out.readline(4096))
        except BaseException:
            self.close()
            raise

    def send(self, request):
        data = (json.dumps(request,allow_nan=False)+'\n').encode()
        if len(data)>4096 or self.writer.write(data)!=len(data):
            raise OSError('MotionBricks command stalled')

    def receive(self):
        chunk = self.reader.read(40000)
        if chunk is None:
            return None
        if not chunk:
            raise OSError('MotionBricks exited')
        self.buffer.extend(chunk)
        if len(self.buffer)>36000:
            raise ValueError('Oversized MotionBricks response')
        n, sep, data = self.buffer.partition(b'\n')
        if not sep:
            return None
        count = int(n)
        if not 10 <= count <= 128:
            raise ValueError('Invalid MotionBricks frame count')
        if len(data)<count*280:
            return None
        frames = np.frombuffer(data,dtype=np.float64).reshape(count,5,7)
        if not np.isfinite(frames).all() or np.max(abs(np.linalg.norm(frames[:,:,3:],axis=-1)-1))>1e-3:
            raise ValueError('Invalid MotionBricks frames')
        self.buffer.clear()
        return frames

    def close(self):
        p = self.process
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=1)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        self.writer.close()
        self.reader.close()


def window(frames, index):
    data = frames[np.clip(np.arange(index-1,index+4),0,len(frames)-1)]
    return data[:,:,:3], data[:,:,3:]


class Planner:
    def __init__(self, worker, fk):
        self.worker, self.fk = worker, fk
        self.tuning = worker.tuning
        self.pending = self.session = None
        self.frames = self.previous = None
        self.tick = self.settle = 0
        self.error = ''
        self.failed = None
        self.warm_q = None
        self.quiet_ticks = 0

    @property
    def phase(self):
        if self.frames is not None:
            return 'walking'
        if self.session is not None:
            return 'planning'
        if self.settle:
            return 'settling'
        if self.pending and self.pending[0] is None and self.warm_q is not None:
            return 'warming'
        return 'ready' if self.warm_q is not None else 'idle'

    def stop(self):
        if self.frames is not None:
            self.settle = 11
        self.frames = self.previous = self.session = None

    def sample(self, command, state, now, *, standing=False):
        self.tick += 1
        self.settle = max(0,self.settle-1)
        # Only reuse the worker's neutral context in the same standing posture.
        # Entry blending always uses live FK, never the idle response.
        if not standing or (self.warm_q is not None and
                            np.max(abs(self.warm_q-state['q'])) > .1):
            self.warm_q = None
            self.quiet_ticks = 0
        if not command or not 0 < command['deadline']-now <= .551:
            self.stop()
            quiet = standing and not self.settle and np.max(np.abs(state['dq'])) < .6
            self.quiet_ticks = self.quiet_ticks+1 if quiet else 0
            try:
                if self.pending and self.worker.receive() is not None:
                    self.pending = None
                if not self.pending and self.quiet_ticks >= 10 and self.warm_q is None and not self.error:
                    q = np.array(state['q'], dtype=float)
                    self.worker.send(dict(reset=True, frame=0, mode=0, speed=0.,
                        move=[0.,0.,0.], yaw=0., turn=0., tick=self.tick, ticks=2,
                        quat=list(map(float,state['quaternion'])), q=q.tolist()))
                    self.pending = None,now,0,None
                    self.warm_q = q
            except (OSError, ValueError) as exc:
                self.pending = self.warm_q = None
                self.error = str(exc)
            return None
        self.quiet_ticks = 0
        session = command['session']
        if session == self.failed:
            self.stop()
            return None
        if self.session != session:
            self.stop()
            self.session = session
            self.error = ''
            self.heading = self.rate = 0.
            self.last_key = None
        try:
            return self.advance(command,state,now)
        except (OSError, ValueError, OverflowError) as exc:
            self.warm_q = None
            self.error = str(exc)
            self.failed = session
            self.stop()
            return None

    def advance(self, cmd, state, now):
        t = self.tuning
        move, turn, speed = cmd['move'], cmd['turn'], cmd['speed']
        if move not in DIRECTIONS or turn not in ('','left','right') or speed not in SPEEDS:
            raise ValueError('Invalid MotionBricks command')
        key = move,turn,speed
        limit = t['command_yaw_rate_rad_s' if move else 'command_inplace_yaw_rate_rad_s']
        target = limit * {'left':1,'right':-1,'':0}[turn]
        delta = t['command_yaw_acceleration_rad_s2']*.02
        self.rate += max(-delta,min(delta,target-self.rate))
        self.heading += self.rate*.02
        if self.pending:
            session, sent, start, intent = self.pending
            frames = self.worker.receive()
            if frames is not None:
                self.pending = None
            if session == self.session:
                if now-sent > (.8 if self.frames is None else .4):
                    raise TimeoutError('MotionBricks plan expired')
                if frames is not None and self.frames is None and intent != key:
                    self.last_key = None
                elif frames is not None:
                    if self.frames is None:
                        start = self.tick
                        self.entry = entry_reference(state,*window(frames,0),self.fk)
                        self.sent_tick = start
                    else:
                        self.previous = self.frames,self.start
                    self.frames,self.start = frames,start
            elif self.pending and now-sent>.8:
                raise TimeoutError('MotionBricks response stalled')

        first = self.frames is None
        index = 0 if first else self.tick-self.start
        interval = min(round(t['replan_interval_s']*50),len(self.frames)-18) if not first else 0
        if turn or abs(self.rate)>1e-6:
            interval = min(interval,15)
        if not self.pending and (key!=self.last_key or not first and index>=interval):
            c,s = math.cos(self.heading),math.sin(self.heading)
            x,y = DIRECTIONS[move]
            request = dict(reset=first and self.warm_q is None, frame=max(0,index), mode=(2 if speed==.5 else 1) if move else 0,
                speed=speed if move else 0., move=[x*c-y*s,x*s+y*c,0.], yaw=self.heading,
                turn=self.rate, tick=self.tick, ticks=2 if first else min(60,self.tick-self.sent_tick))
            self.warm_q = None
            if request['reset']:
                request.update(quat=list(map(float,state['quaternion'])),q=list(map(float,state['q'])))
            self.worker.send(request)
            self.pending = self.session,now,self.tick+t['look_ahead_frames'],key
            self.sent_tick,self.last_key = self.tick,key
        if first:
            return None
        if index>=len(self.frames)-3:
            raise TimeoutError('MotionBricks horizon exhausted')
        current = window(self.frames,index)
        if index<t['blend_frames']:
            prior = window(self.previous[0],self.tick-self.previous[1]) if self.previous else self.entry
            return blend(prior,current,max(0,index)/t['blend_frames'])
        return current
