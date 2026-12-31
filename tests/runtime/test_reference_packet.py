import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from onboardmimic.robots.unitree_g1.bridge.command_packet import encode
from onboardmimic.robots.unitree_g1.preflight import control_process


class ReferencePacketTest(unittest.TestCase):
    def test_policy_imu_uses_original_lowstate_frame_and_fails_closed(self):
        from onboardmimic.backends.reference.feedback import policy_imu
        expected = dict(quaternion=[1.,0.,0.,0.], gyroscope=[.1,.2,.3])
        body = dict(imu_state=expected)
        self.assertIs(policy_imu(body), expected)
        for invalid in ({}, dict(imu_state=None),
                        dict(imu_state=dict(quaternion=[0.,0.,0.,0.],gyroscope=[0.,0.,0.])),
                        dict(imu_state=dict(quaternion=[1.,0.,0.,0.],gyroscope=[0.,float('nan'),0.])),
                        dict(imu_state=dict(quaternion=[1.,0.,0.,0.],gyroscope=[0.,0.]))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):policy_imu(invalid)

    def test_policy_standing_tracks_policy_output_not_fixed_reference(self):
        from unittest.mock import Mock
        from onboardmimic.backends.anchor1.adapter import AnchorBackend
        backend = AnchorBackend()
        baseline = backend.baseline(None)
        actual = [q+.22 for q in baseline]
        status = dict(mode='planner',playing=True,transition_complete=True,
                      reference_qpos=[0,0,.8,1,0,0,0]+baseline,q_target=actual[:])
        gateway=Mock(baseline=baseline,policy_feedback=(100.,status))
        gateway.telemetry.return_value=dict(q=actual,upright=True,max_speed_rad_s=.02)
        gateway.feedback_ready.return_value=True;gateway.feedback_safe.return_value=True
        self.assertTrue(backend.standing_confirmed(gateway,100.01))
        self.assertFalse(backend.standing_confirmed(gateway,100.11))
        status['transition_complete']=False
        self.assertFalse(backend.standing_confirmed(gateway,100.01))
        status['transition_complete']=True;status['q_target'][0]+=.16
        self.assertTrue(backend.standing_confirmed(gateway,100.01))
        status['q_target']=actual[:];status['reference_qpos'][7]+=.1
        self.assertFalse(backend.standing_confirmed(gateway,100.01))

    def test_packet_matches_native_protected_writer_parser(self):
        root = Path(__file__).resolve().parents[2]
        packet = encode([.1]*29, [40.]*29, [3.]*29, stream=47, sequence=12,
                        timestamp_ns=1000000, mode_machine=5)
        self.assertEqual(len(packet), 931)
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)
            (p/'packet').write_bytes(packet)
            (p/'check.cpp').write_text('''#include "onboardmimic/robots/unitree_g1/native_bridge/core.hpp"
#include <fstream>
#include <vector>
#include <cassert>
int main(int argc,char**argv){std::ifstream f(argv[1],std::ios::binary);
std::vector<unsigned char>b((std::istreambuf_iterator<char>(f)),{});
sonic_bridge::Packet p;assert(sonic_bridge::decode(b.data(),b.size(),1000010,p)==sonic_bridge::Parse::ok);
assert(p.seq==12&&p.stream==47&&p.cmd.motor[28].mode==1&&p.cmd.motor[29].mode==0);
b[60]^=1;assert(sonic_bridge::decode(b.data(),b.size(),1000010,p)!=sonic_bridge::Parse::ok);}
''')
            subprocess.run(['g++', '-std=c++17', '-I'+str(root), str(p/'check.cpp'), '-o', str(p/'check')], check=True)
            subprocess.run([str(p/'check'), str(p/'packet')], check=True)

    def test_invalid_commands_refused_and_runner_detected_as_owner(self):
        with self.assertRaises(ValueError):
            encode([float('nan')]*29, [40.]*29, [3.]*29, stream=1, sequence=1, timestamp_ns=1, mode_machine=5)
        self.assertTrue(control_process(['python3', '-m', 'onboardmimic.backends.anchor1.runner']))
        self.assertFalse(control_process(['python3', '-m', 'onboardmimic.backends.anchor1.reference_worker']))
