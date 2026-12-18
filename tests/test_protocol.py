import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import protocol


class ProtocolTests(unittest.TestCase):
    def test_timestamp_roundtrip_is_sub_microsecond(self):
        t = 1797351600.123456
        back = protocol.from_ntp(protocol.to_ntp(t), t)
        self.assertAlmostEqual(back, t, delta=1e-6)

    def test_offset_sign_and_delay(self):
        # master 300 s ahead, 20 ms network each way, 1 ms processing
        off, delay = protocol.offset_and_delay(1000, 1300.020, 1300.021, 1000.041)
        self.assertAlmostEqual(off, 300.0, places=6)
        self.assertAlmostEqual(delay, 0.040, places=6)
        off, _ = protocol.offset_and_delay(1000, 700.020, 700.021, 1000.041)
        self.assertAlmostEqual(off, -300.0, places=6)

    def test_request_response_roundtrip(self):
        req = protocol.build_request(1797351600.5)
        resp = protocol.build_response(req, 1797351600.6)
        protocol.stamp_transmit(resp, 1797351600.7)
        t2, t3 = protocol.parse_response(bytes(resp), req, 1797351600.8)
        self.assertAlmostEqual(t2, 1797351600.6, delta=1e-6)
        self.assertAlmostEqual(t3, 1797351600.7, delta=1e-6)

    def test_rejects_stale_and_short_replies(self):
        req = protocol.build_request(1797351600.5)
        other = protocol.build_request(1797351601.5)
        resp = protocol.build_response(other, 1797351601.6)
        protocol.stamp_transmit(resp, 1797351601.7)
        with self.assertRaises(protocol.ProtocolError):
            protocol.parse_response(bytes(resp), req, 1797351601.8)
        with self.assertRaises(protocol.ProtocolError):
            protocol.parse_response(b"x" * 10, req, 1797351601.8)

    def test_control_messages(self):
        data = protocol.encode({"t": "discover"})
        self.assertEqual(protocol.decode(data)["t"], "discover")
        self.assertIsNone(protocol.decode(b"garbage"))
        self.assertIsNone(protocol.decode(b'{"t": "discover"}'))
        invalid_version = b'{"app":"ntpsm","v":2,"t":"discover"}'
        self.assertIsNone(protocol.decode(invalid_version))


if __name__ == "__main__":
    unittest.main()
