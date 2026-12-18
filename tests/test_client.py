import os
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.client import SyncClient
from app.config import DEADBAND_S


class AdjustableClock:
    def __init__(self):
        self.adjustment = 0.0

    def step(self, delta):
        self.adjustment += delta


class SyncClientTests(unittest.TestCase):
    def test_connection_failure_retries_on_next_cycle(self):
        clock = AdjustableClock()
        client = SyncClient(clock, control_port=None)
        first_socket = Mock()
        first_socket.connect.side_effect = OSError("network unavailable")
        second_socket = Mock()
        events = []
        client.on_event = lambda level, message: events.append((level, message))
        waits = []

        def stop_after_second_cycle(_interval):
            waits.append(None)
            if len(waits) == 2:
                client._stop.set()
            return client._stop.is_set()

        with patch("app.client.socket.socket",
                   side_effect=[first_socket, second_socket]) as socket_factory:
            with patch.object(client, "_check_and_correct", return_value=(0.0, 0.0, 0.0)):
                with patch.object(client._stop, "wait", side_effect=stop_after_second_cycle):
                    client._run()

        self.assertEqual(socket_factory.call_count, 2)
        first_socket.connect.assert_called_once()
        second_socket.connect.assert_called_once()
        self.assertEqual(client.syncs, 1)
        self.assertTrue(any("Waiting for master" in message for _, message in events))

    def test_control_reporting_can_be_disabled(self):
        client = SyncClient(AdjustableClock(), control_port=None)

        with patch("app.client.socket.socket") as socket_factory:
            client._send_control({"t": "report"})

        socket_factory.assert_not_called()

    def test_control_reporting_requires_master_address(self):
        client = SyncClient(AdjustableClock(), control_port=12301)

        with patch("app.client.socket.socket") as socket_factory:
            client._send_control({"t": "report"})

        socket_factory.assert_not_called()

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
