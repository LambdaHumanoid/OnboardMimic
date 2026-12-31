"""Installation profiles for the G1 wizard. Selection never starts a policy."""
import json
import os
import sys
from pathlib import Path
import shlex
from onboardmimic.core.service_units import quote, unit_path
from scripts.install_services import write_atomic
from onboardmimic.robots.unitree_g1.setup_support import run

CHOICES = ('sonic', 'anchor1', 'both')
MARK = '# OM managed WBC profile v1\n'
NAME = '85-om-wbc.conf'


def arguments(parser):
    parser.add_argument('--wbc', choices=CHOICES, help='Controllers / 控制器: sonic, anchor1, both')
    parser.add_argument('--anchor-python', type=Path, help='Prepared Python 3.10+ environment / 已准备的解释器')
    parser.add_argument('--anchor-cache', type=Path, help='Verified archive cache / 下载缓存目录')
    parser.add_argument('--anchor-offline', action='store_true', help='Use existing checkout and cached files only')


def destination(root):
    from onboardmimic.backends.anchor1.resources import REVISION
    return Path(root)/'var'/'anchor1'/REVISION


def render(root, home, profile, lab):
    """Keep Lab's generated ExecStart and PICO parameters intact."""
    unit_path(root)
    unit_path(home)
    if profile not in CHOICES:
        raise ValueError('Unknown WBC profile')
    config = home/'.config/onboardmimic'
    units = home/'.config/systemd/user'
    socket = config/'protection/control.sock'
    env = ['OM_WBC_PROFILE='+profile]
    runtime = env.copy()
    bridge = []
    if profile != 'sonic':
        runtime.append('OM_ANCHOR_CONFIG='+str(destination(root)/'anchor.json'))
        if not lab:
            if len(os.fsencode(socket))>107:
                raise ValueError('Protection socket path exceeds 107 bytes')
            runtime.append('OM_WBC_PROTECTION_SOCKET='+str(socket))
            bridge.append('ONBOARDMIMIC_EXPERIMENTAL_PROTECTION_SOCKET='+str(socket))
    files = {}
    for unit, entries in [('onboardmimic',runtime),('onboardmimic-console',env),('onboardmimic-bridge',bridge)]:
        path = units/(unit+'.service.d')/NAME
        files[path] = MARK+'[Service]\n'+''.join('Environment='+quote(e)+'\n' for e in entries)
    return files


def managed(path, home, roots):
    if path.name != NAME or path.is_symlink() or not path.is_file():
        return False
    current = path.read_text()
    return any(current == render(root, home, profile, lab).get(path)
               for root in roots for profile in CHOICES for lab in (True,False))


def plan(root, home, profile, lab):
    config = home/'.config/onboardmimic'
    socket = config/'protection/control.sock'
    if profile != 'sonic' and not lab:
        path = config/'bridge.env'
        if path.exists():
            for line in path.read_text().splitlines():
                key, sep, value = line.partition('=')
                if sep and key.strip()=='ONBOARDMIMIC_EXPERIMENTAL_PROTECTION_SOCKET' and shlex.split(value)!=[str(socket)]:
                    raise ValueError('Existing bridge socket conflicts with WBC configuration')
    roots = [root]
    manifest = config/'installed_services.json'
    if manifest.is_file():
        old = json.loads(manifest.read_text()).get('root')
        if old:
            roots.append(Path(old))
    files = render(root, home, profile, lab)
    for path in files:
        if path.is_symlink() or (path.exists() and not managed(path,home,roots)):
            raise ValueError('Custom WBC configuration preserved: '+str(path))
    return files


def apply(home, files):
    private = home/'.config/onboardmimic/protection'
    if private.is_symlink():
        raise ValueError('Protection directory must not be a symlink')
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    if private.stat().st_uid!=os.getuid() or private.stat().st_mode & 0o077:
        raise ValueError('Protection directory must be owned by the user and mode 0700')
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path,text,0o600)


def prepare(root, args):
    from scripts import install_anchor1
    dest = destination(root)
    if args.configure_only and (dest/'anchor.json').is_file():
        command = [sys.executable, '-m','scripts.check_anchor1',dest/'anchor.json']
        if args.anchor_python:
            command.extend(['--python',args.anchor_python.absolute()])
        run(command, cwd=root)
    else:
        install_anchor1.install(dest, args.anchor_python, args.anchor_cache, args.anchor_offline)
