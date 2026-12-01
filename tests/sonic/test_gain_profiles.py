import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from onboardmimic.backends.sonic.adapter import controller_args
from onboardmimic.backends.sonic.variants import gain_profile
from onboardmimic.backends.sonic.runtime_assets import verify_gain_support
ROOT=Path(__file__).resolve().parents[2]

class GainProfilesTest(unittest.TestCase):
    def test_independent_configuration_and_launch(self):
        a=gain_profile('release');b=gain_profile('sonic_v1_1')
        self.assertNotEqual(a['id'],b['id']);self.assertEqual(a['kp'],b['kp'])
        self.assertEqual(a['kd'],b['kd']);b['kp'][4]*=1.5
        self.assertEqual(gain_profile('release'),a)
        self.assertEqual(gain_profile('sonic_v1_1')['kp'],a['kp'])
        for model in ('release','sonic_v1_1','low_latency'):
            args=controller_args(ROOT/'onboardmimic/backends/sonic/deploy/onboard','eth0',model=model)
            self.assertEqual(json.loads(args[args.index('--motor-gains-json')+1]),gain_profile(model))

    def test_old_binary_rejected_without_motion_arguments(self):
        for code,output in [(1,''),(0,'old binary')]:
            with patch('subprocess.run',return_value=subprocess.CompletedProcess([],code,output,'')) as run:
                with self.assertRaises(RuntimeError):verify_gain_support(['/binary','eth0','--motor-gains-json','{}'])
                self.assertEqual(run.call_args.args[0],['/binary','--gain-profile-version'])
        with patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,'OM_SONIC_GAIN_PROFILE_V1\n','')):
            verify_gain_support(['/binary','--motor-gains-json','{}'])

    def test_native_profile_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/'probe'
            subprocess.run(['g++','-std=c++17','-O3','-ffast-math','-I',str(ROOT/'onboardmimic/backends/sonic/deploy/src/g1/g1_deploy_onnx_ref/include'),
                            str(ROOT/'tests/native/motor_gain_profile_probe.cpp'),'-o',str(binary)],check=True,capture_output=True)
            for model in ('sonic_v1_1','low_latency'):
                subprocess.run([str(binary),str(ROOT/'onboardmimic/backends/sonic/gains/release.json'),
                                str(ROOT/'onboardmimic/backends/sonic/gains'/(model+'.json'))],check=True,capture_output=True)
