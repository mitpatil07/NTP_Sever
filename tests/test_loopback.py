"""End-to-end test on localhost: a client whose clock is 237 ms wrong must lock to the master."""
import os, sys, time, unittest, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.master import MasterServer
from app.client import SyncClient
from app.discovery import find_masters
from app.relay import UDPRelay


class RealClock:
    def now(self):
        return time.time()


class SkewedClock:
    """A PC whose clock is wrong; step() moves it just like Windows would."""
    def __init__(self, skew):
        self.skew = skew
        self.steps = []

    def now(self):
        return time.time() + self.skew

    def step(self, delta):
        self.skew += delta
        self.steps.append(delta)


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        base = random.randint(20000, 40000)
        self.ports = (base, base + 1)
        self.events = []
        self.master = MasterServer(RealClock(), lambda l, m: self.events.append(m),
                                   ntp_port=self.ports[0], control_port=self.ports[1],
                                   bind_host="127.0.0.1")
        self.master.start()

    def tearDown(self):
        self.master.stop()

    def run_client(self, clock, seconds=2.5):
        states = []
        client = SyncClient(clock, on_event=lambda l, m: self.events.append(m),
                            on_state=states.append,
                            ntp_port=self.ports[0], control_port=self.ports[1])
        client.start("127.0.0.1", interval=0.3)
        time.sleep(seconds)
        client.stop()
        return states

    def test_slow_clock_is_pulled_forward_to_master(self):
        clock = SkewedClock(-0.237)
        states = self.run_client(clock)
        self.assertTrue(states[-1]["connected"])
        self.assertAlmostEqual(clock.skew, 0.0, delta=0.002)
        self.assertLess(abs(states[-1]["offset_ms"]), 2.0)

    def test_fast_clock_is_pulled_back(self):
        clock = SkewedClock(+5.0)
        self.run_client(clock)
        self.assertAlmostEqual(clock.skew, 0.0, delta=0.002)

    def test_master_lists_and_forgets_client(self):
        self.run_client(SkewedClock(0.05))
        time.sleep(0.5)
        self.assertTrue(any("Client connected" in e for e in self.events))
        self.assertTrue(any("Client disconnected" in e for e in self.events))
        self.assertEqual(self.master.snapshot(), [])

    def test_unreachable_master_reports_not_connected(self):
        states = []
        client = SyncClient(SkewedClock(0.0), on_state=states.append,
                            ntp_port=self.ports[0] + 100, control_port=self.ports[1] + 100)
        client.start("127.0.0.1", interval=0.2)
        time.sleep(3.5)
        client.stop()
        self.assertTrue(states and not states[-1]["connected"])

    def test_discovery_finds_master(self):
        found = find_masters(["127.0.0.2"], control_port=self.ports[1], wait=1.0, scan_wait=0.5)
        self.assertEqual([f["ip"] for f in found], ["127.0.0.1"])
        self.assertEqual(found[0]["ntp_port"], self.ports[0])


class RelayLoopbackTests(unittest.TestCase):
    def setUp(self):
        base = random.randint(42000, 50000)
        self.relay_ports = (base, base + 1)
        self.master_ports = (base + 2, base + 3)
        self.relay = UDPRelay(
            ntp_port=self.relay_ports[0],
            control_port=self.relay_ports[1],
            bind_host="127.0.0.1",
            token="test-token")
        self.relay.start()
        self.master = MasterServer(
            RealClock(),
            ntp_port=self.master_ports[0],
            control_port=self.master_ports[1],
            bind_host="127.0.0.1",
            relay_host="127.0.0.1",
            relay_port=self.relay_ports[1],
            relay_ntp_port=self.relay_ports[0],
            relay_token="test-token")
        self.master.start()

    def tearDown(self):
        self.master.stop()
        self.relay.stop()

    def test_relay_discovery_and_sync(self):
        time.sleep(0.2)
        found = find_masters(
            ["127.0.0.1"],
            control_port=self.relay_ports[1],
            wait=1.0,
            scan_wait=0.5,
            relay_hosts=["127.0.0.1"])
        self.assertTrue(found)
        self.assertEqual(found[0]["ntp_port"], self.relay_ports[0])

        states = []
        clock = SkewedClock(0.05)
        client = SyncClient(
            clock,
            on_state=states.append,
            ntp_port=self.relay_ports[0],
            control_port=self.relay_ports[1])
        client.start("127.0.0.1", interval=0.2)
        time.sleep(1.0)
        client.stop()
        self.assertTrue(states and states[-1]["connected"])


if __name__ == "__main__":
    unittest.main()
