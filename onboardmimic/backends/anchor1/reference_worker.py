"""Use Anchor's standard PICO -> H-prime mapping, without SDK/motor ownership."""
import contextlib
import json
from pathlib import Path
import sys
import select
from .skeleton import load_profile
from .controller import mode_button, triggers
import time
import numpy as np
from .resources import activate


def main():
    output = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        activate()
        from deploy.utils.teleop.pico_body import (pico_frame_to_robot, pico_global_to_soma_global)
        from deploy.utils.teleop.pico_smpl_fk import smpl_fk_positions
        from deploy.utils.teleop.sparse_human import select_h_prime_vr5, SparseCausalWindow
        try:
            mapper, profile = load_profile()
        except Exception as exc:
            print("Invalid bundled skeleton:", exc, file=sys.stderr)
            mapper = profile = None

        window = SparseCausalWindow()
        path = Path(sys.argv[1])
        last, last_at, frame = None, None, 0
        mapping = True
        while True:
            if select.select([sys.stdin], [], [], 0)[0]:
                command = sys.stdin.readline()
                if not command: return
                if command.strip() in ('map', 'standby'):
                    mapping = command.strip() == 'map'
                    window.clear()
                    last, last_at, frame = None, None, 0
            now = time.monotonic()
            packet = dict(schema="om.anchor.sparse.v1", calibrated=mapper is not None)
            try:
                value = json.loads(path.read_text())
                packet['button'] = mode_button(value, time.monotonic_ns())
                packet["triggers"] = triggers(value, time.monotonic_ns())
                if mapper is None: raise ValueError("Invalid bundled SMPL-FK profile")
                if value.get('data_source') != 'sdk' or not value.get('receiver_running'):
                    raise ValueError('PICO receiver unavailable')
                file_age = time.time()-value['updated_at_unix']
                stream = value['streams']['body']
                age = stream['age_ms']
                if (not 0 <= file_age < .25 or not stream['fresh'] or type(age) not in (int,float)
                        or not np.isfinite(age) or not 0 <= age+file_age*1000 < 200):
                    raise ValueError('PICO body stale')
                stamp = stream['source_timestamp_ns']
                if type(stamp) is not int or stamp <= 0:raise ValueError('Missing body timestamp')
                if last is not None and stamp < last:raise ValueError('PICO clock regression; restart receiver')
                if stamp != last:
                    poses = np.asarray(stream['payload'],dtype=float)
                    if poses.shape != (24,7) or not np.isfinite(poses).all():raise ValueError('Invalid PICO body')
                    if last_at is not None and now-last_at > .2:window.clear();frame=0
                    sample_at = now-(age/1000+file_age)
                    if mapping:
                        position, quat = poses[:,:3], poses[:,3:]
                        position = smpl_fk_positions(position,quat)
                        position,quat = pico_frame_to_robot(position,quat,transform=profile['pico_frame'],world_yaw_rad=0.)
                        names, rotations = pico_global_to_soma_global(position,quat)
                        vp,vq = select_h_prime_vr5(*mapper.map_global_pose(names,rotations))
                        window.append(vp,vq,frame,source_sequence=stamp,sample_time=sample_at)
                    last_at = sample_at
                    frame+=1;last=stamp
                if mapping:
                    if not window.ready:raise ValueError('Waiting for five distinct PICO samples')
                    positions,orientations,_ = window.arrays()
                    packet.update(positions=positions.tolist(),orientations=orientations.tolist(),
                        source_timestamp_ns=last,source_age_ms=(now-last_at)*1000)
                else:
                    packet.update(standby=True, body_ready=frame >= 5, source_timestamp_ns=last,
                                  source_age_ms=(now-last_at)*1000)
            except (ValueError,KeyError,TypeError,OSError) as exc:
                packet['error'] = str(exc)
            packet['om_reference_published_monotonic'] = time.monotonic()
            output.write(json.dumps(packet,allow_nan=False)+'\n');output.flush()
            time.sleep(.02)

if __name__ == '__main__':main()
