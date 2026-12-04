"""Asset-free tests for the S1 AI wall-contact regression gate."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_s1_races import wall_counts


class RaceLogTests(unittest.TestCase):
    def test_zero_wall_contacts(self):
        self.assertEqual(wall_counts('[info] Physics: 0.3 ms; contacts: 7 car-car impacts, 0 car-wall impacts, 12 car-car and 0 car-wall scrapes'), (0, 0))

    def test_wall_contacts_are_not_hidden_by_successful_engine_exit(self):
        self.assertEqual(wall_counts('Physics: contacts: 5 car-car impacts, 5 car-wall impacts, 151 car-car and 2 car-wall scrapes'), (5, 2))

    def test_final_summary_wins(self):
        first = 'Physics: contacts: 0 car-car impacts, 0 car-wall impacts, 0 car-car and 0 car-wall scrapes\n'
        self.assertEqual(wall_counts(first+'Physics: contacts: 1 car-car impacts, 1 car-wall impacts, 3 car-car and 0 car-wall scrapes'), (1, 0))

    def test_missing_summary_is_not_a_pass(self):
        with self.assertRaises(ValueError):
            wall_counts('Engine exited with code 0')


if __name__ == '__main__':
    unittest.main()
