"""Offline checks for the Forge compatibility policy and metric format."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from ci import check


class CompatibilityCI(unittest.TestCase):
    def evaluate(self, cases, expected):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            path = Path(tmp) / 'metrics'
            ok = check(cases, path, expected)
            lines = path.read_text().splitlines()
        fields = dict(line.split() for line in lines)
        self.assertEqual(len(fields), len(lines))
        return ok, fields

    def test_identity_not_pass_count(self):
        expected = {'busybox': {'cases': 2, 'fail': ['a']}}
        a = dict(suite='busybox', name='a', status='fail')
        b = dict(suite='busybox', name='b', status='pass')
        self.assertTrue(self.evaluate([a, b], expected)[0])
        a['status'] = 'pass'
        self.assertTrue(self.evaluate([a, b], expected)[0])
        for status in ('fail', 'skip', 'error', 'timeout'):
            self.assertFalse(self.evaluate([a, dict(b, status=status)], expected)[0])
        self.assertFalse(self.evaluate([a], expected)[0])
        self.assertFalse(self.evaluate([a, a], expected)[0])

    def test_paired_controls(self):
        expected = {'uutils': {'cases': 1}, 'uutils-control': {'cases': 1, 'fail': ['a']}}
        case = dict(suite='uutils', name='a', status='fail', control='fail')
        ok, fields = self.evaluate([case], expected)
        self.assertTrue(ok)
        self.assertEqual(fields['compat.uutils-control.fail'], '1')
        self.assertEqual(fields['compat.uutils.fail'], '1')
        self.assertFalse(self.evaluate([dict(case, control='pass')], expected)[0])
        self.assertFalse(self.evaluate([dict(case, status='skip')], expected)[0])

    def test_timeout_attribution(self):
        expected = {'ere': {'cases': 1, 'reference_timeout': ['a']}}
        case = dict(suite='ere', name='a', status='timeout', role='reference')
        ok, fields = self.evaluate([case], expected)
        self.assertTrue(ok)
        self.assertEqual(fields['compat.ere.reference_timeout'], '1')
        self.assertEqual(fields['compat.ere.timeout'], '0')
        ok, fields = self.evaluate([dict(case, role='candidate')], expected)
        self.assertFalse(ok)
        self.assertEqual(fields['compat.ere.reference_timeout'], '0')
        self.assertEqual(fields['compat.ere.timeout'], '1')


if __name__ == '__main__':
    unittest.main()
