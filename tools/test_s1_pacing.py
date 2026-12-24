"""Synthetic frame sequences for the local performance check."""
from io import StringIO
import unittest

from check_s1_pacing import intervals, stalls


class FrameLogTests(unittest.TestCase):
    def log(self, *rows):
        return StringIO('frame,sim_s,frame_ms\n' + '\n'.join(rows))

    def test_startup_threshold_and_late_interval(self):
        rows = [f'{i},{i / 60:.4f},16.6' for i in range(1, 21)]
        rows[1] = '2,0.0333,100.0'
        rows[2] = '3,0.0500,100.001'
        rows[-1] = '20,0.3333,125.5'
        self.assertEqual(stalls(intervals(self.log(*rows), 21)), [(3, 100.001), (20, 125.5)])

    def test_missing_duplicate_and_short_output(self):
        for rows in [(), ('1,0,16',), ('1,0,16', '1,0,16'), ('1,0,16', '3,0,16')]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                intervals(self.log(*rows), 3)

    def test_invalid_times(self):
        for value in ('nan', 'inf', '-1', '', 'unknown'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                intervals(self.log(f'1,0,{value}'), 2)


if __name__ == '__main__':
    unittest.main()
