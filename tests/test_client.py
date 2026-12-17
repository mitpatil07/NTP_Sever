import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.client import SyncClient
from app.config import DEADBAND_S


class AdjustableClock:
    def __init__(self):
        self.adjustment = 0.0

    def step(self, delta):
        self.adjustment += delta


class SyncClientTests(unittest.TestCase):
    def test_initial_correction_verifies_to_deadband(self):
        clock = AdjustableClock()
        client = SyncClient(clock)
        bursts = [
            ([(0.002, 0.01)], None),
            ([(0.0008, 0.01)], None),
            ([(0.00016, 0.01)], None),
        ]

        with patch.object(client, "_burst", side_effect=bursts) as burst:
            offset, _, applied = client._check_and_correct(object())

        self.assertEqual(burst.call_count, 3)
        self.assertLessEqual(abs(offset), DEADBAND_S)
        self.assertAlmostEqual(clock.adjustment, applied)


if __name__ == "__main__":
    unittest.main()
