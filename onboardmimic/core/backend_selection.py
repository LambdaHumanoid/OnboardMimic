"""Idle-only WBC replacement; restart the runtime to isolate policy state."""
import json
import os
import threading
from pathlib import Path
from .registry import select


def installed():
    profile = os.environ.get('OM_WBC_PROFILE')
    if profile is None:
        from .registry import BACKENDS
        return tuple(BACKENDS)
    if profile == 'both':
        return ('sonic', 'anchor1')
    if profile not in ('sonic','anchor1'):
        raise ValueError('Unknown WBC profile: '+profile)
    return (profile,)


def selection_path():
    return Path.home()/'.config/onboardmimic/backend-selection.json'


def selected(default, robot_id):
    allowed = installed()
    if len(allowed) == 1:
        return allowed[0]
    path = selection_path()
    if not path.exists(): return default
    value = json.loads(path.read_text())
    if value['robot_id'] != robot_id: raise ValueError('Saved WBC robot mismatch')
    select(robot_id, value['backend_id'])
    return value['backend_id']


def save(robot_id, backend_id):
    path = selection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(robot_id=robot_id, backend_id=backend_id)))
    temp.chmod(0o600)
    os.replace(str(temp), str(path))


class BackendSelection:
    def __init__(self, gateway, restart, input_id=None):
        self.gateway, self.restart, self.input_id = gateway, restart, input_id
        self.pending = None
        self.error = ''
        self.generation = 0
        self.before_connection = False

    def idle(self):
        g = self.gateway
        replay = getattr(g, 'reference_replay', None)
        if replay and replay.busy:
            raise ValueError('请等待回放停止确认 / Wait for replay to stop')
        if getattr(g,'mode_pending',False) or getattr(getattr(g,'lease',None),'owner',None):
            raise ValueError('控制权尚未释放，请先停止控制 / Stop control and wait for ownership release')
        if g.phase != 'stopped' or g.alive() or getattr(g,'start_pending',False):
            raise ValueError('请先停止控制器再切换 WBC / Stop the controller before switching WBC')
        if g.protection_executor:
            p = g.protection_executor.snapshot()
            if not p.get('fresh'):
                waiting = getattr(g.protection_executor,'awaiting_first_connection',None)
                if (waiting and waiting() is True and not p.get('armed') and not p.get('watching')
                        and g.robot.connection().unstarted() is True and waiting() is True):
                    return True
                raise ValueError('保护桥状态过期，请重新连接服务 / Bridge status stale, reconnect services')
            if not p.get('estopped') or p.get('armed') or p.get('watching'):
                raise ValueError('请在机器人可靠支撑后点击急停控制器，等待保护桥确认 / Support the robot, press E-stop and wait for bridge confirmation')
        return False

    def request(self, backend_id, robot_id):
        # Caller owns the lifecycle lock. Reserve before slow asset validation.
        before_connection = self.idle()
        if self.pending: raise ValueError('WBC 切换中 / WBC switch in progress')
        if robot_id != self.gateway.robot.id: raise ValueError('Robot switching is not supported')
        if backend_id not in installed():
            raise ValueError('当前安装不包含所选 WBC / WBC not installed')
        _, backend = select(robot_id, backend_id)
        if self.input_id and self.input_id not in backend.supported_inputs:
            raise ValueError('WBC does not support the configured tracking input')
        if backend.requires_protected_output and not self.gateway.protection_executor:
            raise ValueError('WBC requires the OM protection bridge')
        if backend_id == self.gateway.backend.id: return
        self.pending, self.error = backend_id, ''
        self.before_connection = before_connection
        self.generation += 1
        threading.Thread(target=self.prepare, args=(backend, self.generation), daemon=True).start()

    def cancel(self):
        self.generation += 1
        self.pending = None
        self.before_connection = False

    def prepare(self, backend, generation):
        try:
            if hasattr(backend, 'initialize_model_selection'): backend.initialize_model_selection()
            backend.validate_switch()
            with self.gateway.lock:
                if generation != self.generation: return
                if self.idle() != self.before_connection:
                    raise ValueError('连接状态已变化，请重试 / Connection changed, retry selection')
                self.restart(backend.id)
        except Exception as exc:
            with self.gateway.lock:
                if generation == self.generation:
                    self.error, self.pending = str(exc), None
                    self.before_connection = False

    def offline_replacement(self):
        # prepare() already rechecked under the lock. Pending blocks launches.
        # Do not cancel a writer that appeared after a configuration-only switch.
        g = self.gateway
        return bool(self.pending and self.before_connection and g.phase == 'stopped'
                    and not g.alive() and not getattr(g,'start_pending',False))

    def snapshot(self):
        return dict(supported=True, pending=self.pending, error=self.error)
