"""SkyDive HTTP projections and optional fresh RGB-D snapshots."""
import base64
import json
import logging
import os
from pathlib import Path
import stat
import time

CAMERAS = {'head.jpg': 'OM_RGBD_DIR', 'depth.jpg': 'OM_RGBD_DIR',
           'left_wrist.jpg': 'OM_LEFT_WRIST_DIR', 'left_wrist_depth.jpg': 'OM_LEFT_WRIST_DIR'}
CAMERA_ROUTES = {'/api/camera/'+name for name in CAMERAS}
CAMERA_PAIRS = (('head.jpg','depth.jpg'),('left_wrist.jpg','left_wrist_depth.jpg'))


def display_config(static):
    """Expose only display data. Camera directories and local paths stay private."""
    config = dict(cameras=[Path(name).stem for name, key in CAMERAS.items() if os.getenv(key)],
                  guide={}, example=True)
    custom = os.getenv('OM_SKYDIVE_GUIDE')
    path = Path(custom) if custom else static / 'skydive-guide.json'
    try:
        with path.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('Guide exceeds 64 KiB')
        data = json.loads(raw.decode('utf-8'))
        guide = {}
        for lang in ('zh-CN', 'en'):
            if lang not in data:
                continue
            item = data[lang]
            goal = item['goal']
            if not isinstance(goal, str) or not goal.strip():
                raise ValueError('Expected a nonempty goal')
            row = dict(goal=goal, important=item.get('important', ''))
            if not isinstance(row['important'], str):
                raise ValueError('Expected important text')
            for key in ('steps', 'tips'):
                values = item.get(key, [])
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    raise ValueError('Expected a list of strings')
                row[key] = values
            guide[lang] = row
        if not guide:
            raise ValueError('Missing guide language')
        config.update(guide=guide, example=not custom)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        logging.getLogger(__name__).warning('SkyDive guide unavailable: %s', exc)
    return config


def camera(name):
    if name not in CAMERAS:
        return None
    directory = os.environ.get(CAMERAS[name])
    if not directory:
        return None
    try:
        fd = os.open(Path(directory)/name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or not 0 <= time.time()-info.st_mtime < 1
                    or not 4 < info.st_size <= 2_097_152):
                return None
            data = stream.read(info.st_size)
            if data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'):
                return data
    except OSError:
        pass
    return None


def _pair_id(data):
    if data and data.startswith(b'\xff\xd8\xff\xfe\x00\x0eOMP1') and len(data)>=18:
        return data[10:18]
    return None


def project(state, images=False):
    if state.get('backend') != 'anchor1' or not state.get('skydive'):
        raise ValueError('Select Anchor 1')
    result = dict(state['skydive'], input_mode=state['input_mode'])
    telemetry = state.get('telemetry', {})
    # The simulator's CLI reads these two fields after each synchronous action.
    # Object/scene success is deliberately absent without a perception source.
    result['task'] = dict(stage_text=result.get('action_error') or result.get('action'),
                          robot_stable=bool(result['ready'] and telemetry.get('upright')
                              and telemetry.get('fresh') and telemetry.get('valid')
                              and not telemetry.get('faults') and telemetry.get('max_speed_rad_s',99)<.6))
    if images:
        result['images'] = {}
        for pair in CAMERA_PAIRS:
            # A producer may replace its two files between reads.
            for _ in range(2):
                a,b=map(camera,pair)
                if _pair_id(a)==_pair_id(b):
                    for name,data in zip(pair,(a,b)):
                        if data:
                            result['images'][Path(name).stem] = 'data:image/jpeg;base64,'+base64.b64encode(data).decode()
                    break
    return result


def execute(console, body, wait=False):
    if set(body) != {'action','revision'} or not all(isinstance(v,str) for v in body.values()):
        raise ValueError('Expected action and revision')
    with console.mode_lock:
        result = project(console.backend.command('page_action',operation=body['action'],revision=body['revision']))
    if wait:
        # Local SkyDive clients issue sequential actions. Never retry a command.
        revision = result['revision']
        deadline = time.monotonic()+6
        while (result['busy'] or not result['task']['robot_stable']) and time.monotonic() < deadline:
            time.sleep(.1)
            result = project(console.backend.status())
            if result['revision'] != revision:
                raise ValueError('SkyDive session changed')
        if not result['task']['robot_stable'] or result.get('action_error'):
            raise ValueError('Action not confirmed. Check state before continuing')
    return result
