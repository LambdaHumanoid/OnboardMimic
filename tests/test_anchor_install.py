"""Isolated installation tests. No network, services or hardware."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import install_anchor1, install_jp6, wbc_profiles, install_services


class AnchorInstallTest(unittest.TestCase):
    def test_motionbricks_only_target_build(self):
        for major, flag in [('8', '--buildOnly'), ('10', '--skipInference')]:
            with self.subTest(major=major), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                out = root/'deploy/target/release'
                out.mkdir(parents=True)
                def invoke(cmd, **kwargs):
                    for arg in cmd:
                        if str(arg).startswith('--saveEngine='):
                            Path(arg.split('=',1)[1]).write_bytes(b'planner')
                with patch.object(install_anchor1, 'require_idle'), \
                     patch.object(install_anchor1.subprocess, 'check_output', return_value=major), \
                     patch.object(install_anchor1, 'run', side_effect=invoke) as run:
                    install_anchor1.build_gpu_planner(root, Path('python'))
                commands = [call.args[0] for call in run.call_args_list]
                self.assertIn('scripts.convert_anchor_planner', commands[0])
                self.assertIn(flag, commands[1])
                self.assertIn('--noTF32', commands[1])
                self.assertEqual([c[-1] for c in commands[2:]], ['planner','comparison'])
                self.assertEqual((out/'planner.engine').read_bytes(), b'planner')

    def test_reconfigure_validates_explicit_interpreter_without_rebuilding(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder, patch.object(wbc_profiles,'run') as run, \
                patch.object(install_anchor1,'install') as install:
            root = Path(folder)
            dest = wbc_profiles.destination(root)
            dest.mkdir(parents=True)
            path = dest/'anchor.json'
            path.write_text('{}')
            args = SimpleNamespace(configure_only=True,anchor_python=root/'env/bin/python')
            wbc_profiles.prepare(root,args)
            self.assertEqual(run.call_args.args[0][-3:],[path,'--python',args.anchor_python])
            install.assert_not_called()
            self.assertEqual(path.read_text(),'{}')

    def test_verified_cache_and_offline_miss(self):
        with tempfile.TemporaryDirectory() as folder, patch('urllib.request.urlopen') as urlopen:
            cache = Path(folder)
            url = 'https://example.invalid/model.tgz'
            digest = hashlib.sha256(b'valid').hexdigest()
            with self.assertRaisesRegex(ValueError, 'Missing offline'):
                install_anchor1.acquire(cache, url, digest, True)
            path = cache/'model.tgz'
            path.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                install_anchor1.acquire(cache, url, digest, False)
            path.write_bytes(b'valid')
            self.assertEqual(install_anchor1.acquire(cache, url, digest, True), path)
            urlopen.assert_not_called()

    def test_jp6_controller_profiles(self):
        for profile in wbc_profiles.CHOICES:
            steps = install_jp6.install_steps(Path('/ws'),False,False,
                {'engine_policy':'build_on_target'},wbc=profile)
            commands = [' '.join(map(str,args)) for args,_ in steps]
            self.assertIn('--wbc '+profile,commands[-1])
            self.assertIn('--lab',commands[-1])
            self.assertIn('check_prebuilt.py',' '.join(commands))
            self.assertEqual('build_models.sh' in ' '.join(commands),profile!='anchor1')

    def test_generated_profile_migration_and_socket_conflict(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            config=home/'.config/onboardmimic'
            config.mkdir(parents=True)
            old,new=home/'old',home/'new'
            path=home/'.config/systemd/user/onboardmimic.service.d'/wbc_profiles.NAME
            text=wbc_profiles.plan(old,home,'both',False)[path]
            migrate=install_services.migrate_generated_dropin
            self.assertEqual(migrate('onboardmimic.service',text,old,new,config),
                             wbc_profiles.plan(new,home,'both',False)[path])
            self.assertIsNone(migrate('onboardmimic.service',text+'Environment=X=1',old,new,config))
            (config/'bridge.env').write_text('ONBOARDMIMIC_EXPERIMENTAL_PROTECTION_SOCKET=/other')
            with self.assertRaisesRegex(ValueError,'conflicts'):
                wbc_profiles.plan(new,home,'anchor1',False)
