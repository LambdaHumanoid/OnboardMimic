"""Explicit adapter selection. Unknown or incompatible pairs fail before I/O."""
from importlib import import_module
from .contracts import RobotAdapter, WBCBackend, TrackingInput

ROBOTS = {'unitree_g1': 'onboardmimic.robots.unitree_g1.adapter:G1Adapter'}
BACKENDS = {'sonic': 'onboardmimic.backends.sonic.adapter:SonicBackend',
            'anchor1': 'onboardmimic.backends.anchor1.adapter:AnchorBackend'}
DEFAULT_ROBOT = 'unitree_g1'
DEFAULT_BACKEND = 'sonic'


def register_robot(name, factory):
    if name in ROBOTS:
        raise ValueError('Robot already registered: '+name)
    ROBOTS[name] = factory


def register_backend(name, factory):
    if name in BACKENDS:
        raise ValueError('Backend already registered: '+name)
    BACKENDS[name] = factory


def construct(registry, name, expected):
    if name not in registry:
        raise ValueError('Unknown adapter: '+name)
    factory = registry[name]
    if isinstance(factory, str):
        module, symbol = factory.split(':')
        factory = getattr(import_module(module), symbol)
    value = factory()
    if not isinstance(value, expected) or value.id != name:
        raise ValueError('Invalid adapter contract: '+name)
    return value


def select(robot=DEFAULT_ROBOT, backend=DEFAULT_BACKEND):
    body = construct(ROBOTS, robot, RobotAdapter)
    controller = construct(BACKENDS, backend, WBCBackend)
    _validate_pair(body, controller)
    return body, controller


def _validate_pair(body, controller):
    if body.id not in controller.compatible_robots:
        raise ValueError('Unsupported robot/backend pair: '+body.id+'/'+controller.id)
    import math
    if type(body.joint_count) is not int or body.joint_count <= 0:
        raise ValueError('Robot must define a positive joint count')
    from .contracts import InputMode
    modes = controller.modes
    if not modes or any(not isinstance(m, InputMode) or not isinstance(m.id, str) or not m.id
                        or type(m.timeout_s) not in (int, float) or not math.isfinite(m.timeout_s)
                        or m.timeout_s <= 0 for m in modes):
        raise ValueError('Backend must declare valid input modes')
    names = {m.id for m in modes}
    if len(names) != len(modes) or controller.initial_mode not in names or 'replay' in names:
        raise ValueError('Invalid initial or duplicate/reserved input mode')
    if 'pose' in controller.capabilities and 'planner' not in controller.capabilities:
        if controller.mode_spec(controller.initial_mode).role != 'standing':
            raise ValueError('Pose-only WBC requires standing standby as its initial mode')
        if 'pose' not in names or controller.mode_spec('pose').fallback != controller.initial_mode:
            raise ValueError('Pose-only WBC must return from Pose to standing standby')
    for mode in modes:
        if mode.stop_action not in ('hold', 'fallback', 'halt') or (mode.stop_action == 'fallback' and mode.fallback is None):
            raise ValueError('Invalid mode stop action')
        if mode.fallback is not None and (mode.fallback not in names or mode.fallback == mode.id):
            raise ValueError('Invalid mode fallback')
        seen = {mode.id}
        target = mode.fallback
        while target is not None:
            if target in seen: raise ValueError('Cyclic mode fallback')
            seen.add(target)
            target = controller.mode_spec(target).fallback
    if type(controller.max_speed) not in (int,float) or not math.isfinite(controller.max_speed) or controller.max_speed < 0:
        raise ValueError('Backend must define a finite nonnegative speed limit')
    target = controller.baseline(body)
    if len(target) != body.joint_count or not all(type(q) in (int,float) and math.isfinite(q) for q in target):
        raise ValueError('Backend reference does not match robot joints')


def catalog():
    """Public adapter metadata only; registration is not deployment readiness.

    Use the same compatibility checks as runtime selection. Never instantiate a
    transport, connection workflow, installer or model to populate the console.
    """
    robots = [construct(ROBOTS, name, RobotAdapter) for name in sorted(ROBOTS)]
    backends = [construct(BACKENDS, name, WBCBackend) for name in sorted(BACKENDS)]
    pairs = []
    for body in robots:
        for controller in backends:
            if body.id in controller.compatible_robots:
                _validate_pair(body, controller)
                pairs.append({'robot_id': body.id, 'backend_id': controller.id})
    return {
        'robots': [{'id': r.id, 'label': r.label, 'joint_count': r.joint_count} for r in robots],
        'backends': [{'id': b.id, 'label': b.label,
                      'capabilities': sorted(b.capabilities),
                      'supported_inputs': sorted(b.supported_inputs),
                      'input_modes': [dict(id=m.id, label=m.label, role=m.role) for m in b.modes],
                      'initial_mode': b.initial_mode,
                      'max_speed': b.max_speed} for b in backends],
        'pairs': pairs,
    }


def lab_support(robot_id):
    """Capability metadata only; independent of live recording readiness."""
    result = []
    for name in sorted(BACKENDS):
        backend = construct(BACKENDS, name, WBCBackend)
        if robot_id in backend.compatible_robots and backend.supports_recording:
            result.append(dict(id=backend.id, label=backend.label,
                               recording_supported=True, replay_supported=backend.supports_reference_replay,
                               versions=backend.lab_versions() if hasattr(backend, 'lab_versions') else []))
    return result


INPUTS = {'pico': 'onboardmimic.inputs.pico.adapter:PicoInput'}


def register_input(name, factory):
    if name in INPUTS:
        raise ValueError('Input already registered: '+name)
    INPUTS[name] = factory


def select_input(name):
    return construct(INPUTS, name, TrackingInput)
