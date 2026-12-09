"""Release variant installation must retain target qualification and isolation."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from onboardmimic.backends.sonic import install_variants as installer


class VariantInstallationTests(unittest.TestCase):
    def test_package_requires_both_variants_and_only_pinned_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = {'sha256': {'model.onnx': hashlib.sha256(b'model').hexdigest()}}
            with patch.object(installer, 'model_artifacts', return_value=recipe):
                for model in installer.EXTRA_VARIANTS:
                    folder = root/model; folder.mkdir()
                    (folder/'model.onnx').write_bytes(b'model')
                    (folder/'qualification.json').write_text('untrusted')
                self.assertEqual(len(installer.verified_sources(root)), 2)
                (root/'low_latency/model.onnx').write_bytes(b'corrupt')
                with self.assertRaisesRegex(ValueError, 'corrupt'):
                    installer.verified_sources(root)
                (root/'low_latency/model.onnx').unlink()
                with self.assertRaisesRegex(ValueError, 'missing'):
                    installer.verified_sources(root)

    def test_target_flags_are_version_specific(self):
        self.assertIn('--buildOnly', installer.build_flags(8))
        self.assertIn('--skipInference', installer.build_flags(10))
        for major in (8, 10):
            self.assertIn('--noTF32', installer.build_flags(major))
        with self.assertRaises(ValueError): installer.build_flags(9)

    def test_failed_rebuild_revokes_old_qualification_before_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); folder = root/'policy/sonic_v1_1'; folder.mkdir(parents=True)
            approval = folder/'qualification.json'; approval.write_text('{"passed":true}')
            with patch.dict('sys.modules', tensorrt=SimpleNamespace(__version__='8.5.2')), \
                    patch.object(installer, 'require_idle'), patch.object(installer, 'fetch_sources'), \
                    patch.object(installer, 'run', side_effect=RuntimeError('build failed')), \
                    patch.object(installer, 'validate') as validate:
                with self.assertRaisesRegex(RuntimeError, 'build failed'): installer.install(root)
                self.assertFalse(approval.exists())
                validate.assert_not_called()

    def test_running_controller_prevents_any_mutation(self):
        with patch.object(installer, 'require_idle', side_effect=RuntimeError('active')), \
                patch.object(installer, 'fetch_sources') as fetch:
            with self.assertRaisesRegex(RuntimeError, 'active'): installer.install()
            fetch.assert_not_called()

    def test_installer_keeps_variants_separate_and_validates_both(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); planner = root/'onboard/engines/planner_fp32.engine'
            planner.parent.mkdir(parents=True); planner.write_bytes(b'current planner')
            def fetch(folder, model): folder.mkdir(parents=True)
            with patch.dict('sys.modules', tensorrt=SimpleNamespace(__version__='10.3')), \
                    patch.object(installer, 'require_idle'), patch.object(installer, 'fetch_sources', side_effect=fetch), \
                    patch.object(installer, 'run') as run, patch.object(installer, 'validate') as validate:
                installer.install(root)
                self.assertEqual(run.call_count, 4)
                self.assertEqual([c.kwargs['variant_id'] for c in validate.call_args_list], list(installer.EXTRA_VARIANTS))
                for model in installer.EXTRA_VARIANTS:
                    self.assertEqual((root/'policy'/model/'engines/planner_fp32.engine').read_bytes(), b'current planner')


if __name__ == '__main__': unittest.main()
