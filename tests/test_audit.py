import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from in_pan_validation_claim_audit.audit import audit, claims, evidence, prose
from in_pan_validation_claim_audit.phrases import PANVALIDATION, NOPANVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((PANVALIDATION, 50), (NOPANVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOPANVALIDATION:
            self.assertTrue(any(p in phrase for p in PANVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in PANVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate PAN; verify PAN number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate pan\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.in_.pan\nstdnum.in_.pan.validate(x)', 'from stdnum.in_ import pan as card\ncard.is_valid(x)', 'from stdnum.in_.pan import validate as check\ncheck(x)', 'from custom import is_valid_pan\nis_valid_pan(x)', 'obj.check_permanent_account_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.in_.pan import validate\nvalidate = other\nvalidate(x)', 'from stdnum.in_ import pan\npan = other\npan.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate PAN.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.in_.pan import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'in_pan_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-in-pan-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.in_.pan import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate PAN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-in-pan-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('on' + 'rc', 'roman' + 'ian', 'trade reg' + 'ister'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'in_pan_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_pan(self):
        from stdnum.in_ import pan
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'mask', 'info'):
            self.assertTrue(callable(getattr(pan, name)))
        for name in ('format', 'calc_check_digit', 'checksum', 'to_iban'):
            self.assertFalse(hasattr(pan, name), name)
        for value in ('ACUPA7085R', 'acupa7085r', ' ACUPA7085R ', 'ACUPA 7085 R',
                      'ACUPA-7085-R', 'AAPPV8261K', 'ABMPA3211G', 'ACUPA0001R',
                      'AAAAA9999Z', 'AAAPA1234A', 'ACUPA7085S'):
            self.assertTrue(pan.is_valid(value), value)
        cases = ((InvalidLength, ('ACUPA7085', 'ACUPA7085RR', '', 'ACUPA708')),
                 (InvalidFormat, ('1CUPA7085R', 'ACUPA70851', 'ACUP17085R',
                                  'ＡＣＵＰＡ７０８５Ｒ')),
                 (InvalidComponent, ('ABMXA3211G', 'ACUPA0000R', 'ZZZZZ9999Z',
                                     'ABCDE1234F')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    pan.validate(value)
        self.assertEqual(pan.compact(' acupa 7085-r '), 'ACUPA7085R')
        self.assertEqual(pan.validate('acupa7085r'), 'ACUPA7085R')
        self.assertEqual(pan.mask('AAPPV8261K'), 'AAPPVXXXXK')
        self.assertEqual(pan.info('AAPPV8261K')['holder_type'], 'Individual')
        self.assertEqual(pan.info('AAACA1234Z')['holder_type'], 'Company')


if __name__ == '__main__':
    unittest.main()
