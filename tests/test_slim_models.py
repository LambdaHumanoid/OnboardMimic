"""Prebuilt models omit development inputs without bypassing verification."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from onboardmimic.backends.sonic.build_release import verify_planner_conversion
from onboardmimic.backends.sonic import source_validation as validation

ROOT=Path(__file__).resolve().parents[1]

class SlimModelsTests(unittest.TestCase):
    def report(self):
        return dict(passed=True,models={'planner_sonic.onnx':'original','planner_orin_compatible.onnx':'compatible'},
                    cases=[dict(mode=m,seed=s,perturbed_context=p,passed=True) for m in (0,1,4) for s in (0,42,1234,65535) for p in (False,True)])

    def test_conversion_proof_binds_both_models_and_all_cases(self):
        report=self.report();self.assertEqual(verify_planner_conversion(report,'original','compatible')['cases'],24)
        for key in report['models']:
            bad=copy.deepcopy(report);bad['models'][key]='other'
            with self.assertRaises(ValueError):verify_planner_conversion(bad,'original','compatible')
        for change in ('missing','duplicate','failed'):
            bad=copy.deepcopy(report)
            if change=='missing':bad['cases'].pop()
            elif change=='duplicate':bad['cases'][-1]=bad['cases'][0]
            else:bad['cases'][0]['passed']=False
            with self.assertRaises(ValueError):verify_planner_conversion(bad,'original','compatible')

    def test_source_inventory_still_requires_development_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in validation.BINARIES+validation.RESOURCES:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'x')
            with patch.object(validation.subprocess,'check_output',return_value=b''):
                with self.assertRaisesRegex(RuntimeError,'planner_sonic.onnx'):validation.inventory(root)
                p=root/validation.DEPLOY/'planner/target_vel/V2/planner_sonic.onnx';p.write_bytes(b'original')
                self.assertIn(str(p.relative_to(root)),validation.inventory(root))

    def test_prebuilt_build_never_downloads_original_and_requires_checksum_audit(self):
        for fail in (False,True):
            with self.subTest(checksum_failure=fail), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);relative=Path('onboardmimic/backends/sonic/deploy/onboard/build_models.sh')
                script=root/relative;script.parent.mkdir(parents=True);shutil.copyfile(ROOT/relative,script)
                fake=root/'fake.py';log=root/'calls.jsonl'
                fake.write_text('''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:]
with open(os.environ['CALL_LOG'],'a') as f:f.write(json.dumps(a)+'\\n')
if a and a[0]=='-c':print('10')
if any('check_prebuilt.py' in x for x in a) and os.environ['FAIL_CHECK']=='1':sys.exit(4)
for x in a:
 if x.startswith('--saveEngine='):Path(x.split('=',1)[1]).write_bytes(b'engine')
if a and a[0]=='validate_planner_engine.py':Path(a[2]).write_text('{}')
''');fake.chmod(0o755)
                env=dict(os.environ,PYTHON=str(fake),TRTEXEC=str(fake),CALL_LOG=str(log),FAIL_CHECK='1' if fail else '0')
                result=subprocess.run(['bash',str(script),'--prebuilt'],env=env,capture_output=True,text=True)
                calls=[json.loads(s) for s in log.read_text().splitlines()]
                self.assertEqual(result.returncode,4 if fail else 0,result.stderr)
                joined='\n'.join(' '.join(c) for c in calls)
                self.assertIn('check_prebuilt.py --files-only',joined)
                for forbidden in ('download_from_hf','convert_layernorm','planner_sonic.onnx','validate_planner.py'):
                    self.assertNotIn(forbidden,joined)
                if fail:self.assertEqual(len(calls),2)
                else:
                    self.assertIn('planner_orin_compatible.onnx',joined)
                    self.assertIn('validate_planner_engine.py',joined)
