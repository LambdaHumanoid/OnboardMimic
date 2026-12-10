from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
class OperationVoiceQueueTest(unittest.TestCase):
    def test_bounded_queue_expiry_and_protection_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/'probe'
            subprocess.run(['g++','-std=c++17','-pthread','-I',str(ROOT/'onboardmimic/robots/unitree_g1/native_bridge'),str(ROOT/'tests/native/operation_voice_queue.cpp'),'-o',str(binary)],check=True)
            subprocess.run([str(binary)],check=True)
