"""Offline checks for latency reports and the distribution of fallback records."""
from pathlib import Path
import tempfile
import unittest

from bench import TAIL, p95_ns, tail_fixtures


class TailTests(unittest.TestCase):
    def test_nearest_rank(self):
        for n, rank in [(8, None), (99, None), (100, 95), (101, 96), (200, 190)]:
            samples = [{'ns': i} for i in range(n, 0, -1)]
            self.assertEqual(p95_ns(samples), rank)
            self.assertEqual(samples[0]['ns'], n)

    def test_outlier_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for n in (4, 256, 516):
                tail_fixtures(folder, n)
                for _, _, file, _, _ in TAIL:
                    lines = (folder / file).read_bytes().splitlines(keepends=True)
                    self.assertEqual(len(lines), n)
                    if file == 'mixed':
                        self.assertEqual([i for i, row in enumerate(lines) if not row.isascii()],
                                         list(range(0, n, 100)))
                    elif file.endswith('-first'):
                        outlier, row = lines[:2]
                        self.assertNotEqual(outlier, row)
                        self.assertEqual(lines[1:], [row] * (n - 1))
                        prefix = file.removesuffix('-first')
                        self.assertEqual((folder / f'{prefix}-last').read_bytes(), row * (n - 1) + outlier)
                        expected = b''.join(row if i % 256 else outlier for i in range(n))
                        self.assertEqual((folder / f'{prefix}-burst').read_bytes(), expected)


if __name__ == '__main__':
    unittest.main()
