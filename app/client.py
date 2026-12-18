"""Client PC: keeps this PC's clock locked to the master."""
import socket
import threading
import time

from . import protocol
from .config import (BURST_SAMPLES, CONTROL_PORT, DEADBAND_S, FAILS_BEFORE_LOST,
                     MAX_ACCEPTABLE_DELAY_S, NTP_PORT, SAMPLE_GAP_S,
                     SAMPLE_TIMEOUT_S, SYNC_INTERVAL_S, VERIFY_SAMPLES)


class SyncError(Exception):
    pass


class SyncClient:
    def __init__(self, clock, on_event=None, on_state=None,
                 ntp_port=NTP_PORT, control_port=CONTROL_PORT, peer_name="master"):
        self.clock = clock
        self.on_event = on_event or (lambda level, msg: None)
        self.on_state = on_state or (lambda state: None)
        self.ntp_port = ntp_port
        self.control_port = control_port
        self.peer_name = peer_name
        self._stop = threading.Event()
        self._thread = None
        self.master_ip = None
        self.interval = SYNC_INTERVAL_S
        self.syncs = 0

    # -- lifecycle -------------------------------------------------------------
    def start(self, master_ip, interval=SYNC_INTERVAL_S):
        self.stop()
        self.master_ip = master_ip
        self.interval = interval
        self.syncs = 0
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=5)
            self._thread = None
            self._send_control({"t": "bye"})
        elif thread is threading.current_thread():
            self._send_control({"t": "bye"})

    # -- measuring -----------------------------------------------------------------
    def _one_sample(self, sock):
        clock = self.clock
        t1 = clock.now()
        request = protocol.build_request(t1)
        sock.send(request)
        deadline = time.monotonic() + SAMPLE_TIMEOUT_S
        while True:
            sock.settimeout(max(0.01, deadline - time.monotonic()))
            data = sock.recv(512)
            t4 = clock.now()
            try:
                t2, t3 = protocol.parse_response(data, request, t4)
            except protocol.ProtocolError as e:
                if "stale" in str(e) and time.monotonic() < deadline:
                    continue
                raise
            return protocol.offset_and_delay(t1, t2, t3, t4)   # (offset, delay)

    def _burst(self, sock, count):
        samples, last_err = [], None
        for i in range(count):
            if self._stop.is_set():
                break
            try:
                samples.append(self._one_sample(sock))
            except (OSError, protocol.ProtocolError) as e:
                last_err = e
            if i < count - 1:
                self._stop.wait(SAMPLE_GAP_S)
        return samples, last_err

    def _check_and_correct(self, sock):
        """One full cycle. Returns (residual_offset_s, delay_s, applied_s)."""
        samples, err = self._burst(sock, BURST_SAMPLES)
        if not samples:
            raise SyncError(str(err) if err else "no reply from master")
        offset, delay = min(samples, key=lambda s: s[1])      # lowest delay = best
        if delay > MAX_ACCEPTABLE_DELAY_S:
            raise SyncError("network too slow (round trip %.0f ms)" % (delay * 1000))
        applied = 0.0
        for _ in range(3):
            if abs(offset) <= DEADBAND_S:
                break
            step = offset if abs(offset) > 0.003 else offset * 0.8
            self.clock.step(step)
            applied += step
            check, _ = self._burst(sock, VERIFY_SAMPLES)
            if not check:
                break
            offset, delay = min(check, key=lambda s: s[1])
            if abs(offset) <= DEADBAND_S:
                break
        return offset, delay, applied

    # -- main loop --------------------------------------------------------------------
    def _run(self):
        connected = False
        fails = 0
        while not self._stop.is_set():
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                try:
                    sock.connect((self.master_ip, self.ntp_port))
                except OSError as e:
                    fails += 1
                    if fails == 1 and not connected:
                        self.on_event("warn", "Waiting for %s %s: %s"
                                      % (self.peer_name, self.master_ip, e))
                    if fails >= FAILS_BEFORE_LOST:
                        if connected:
                            self.on_event("error", "Lost connection to %s: %s"
                                          % (self.peer_name, e))
                        connected = False
                        self.on_state({"connected": False, "message": str(e),
                                       "syncs": self.syncs})
                else:
                    try:
                        offset, delay, applied = self._check_and_correct(sock)
                    except SyncError as e:
                        fails += 1
                        if fails == 1 and not connected:
                            self.on_event("warn", "Waiting for %s %s: %s"
                                          % (self.peer_name, self.master_ip, e))
                        if fails >= FAILS_BEFORE_LOST:
                            if connected:
                                self.on_event("error", "Lost connection to %s: %s"
                                              % (self.peer_name, e))
                            connected = False
                            self.on_state({"connected": False, "message": str(e),
                                           "syncs": self.syncs})
                    except OSError as e:
                        # e.g. the clock could not be changed (not Administrator)
                        self.on_event("error", "Cannot adjust clock: %s" % e)
                        self.on_state({"connected": False, "message": str(e),
                                       "syncs": self.syncs})
                        connected = False
                    else:
                        fails = 0
                        self.syncs += 1
                        if not connected:
                            connected = True
                            self.on_event("ok", "Connected to %s %s"
                                          % (self.peer_name, self.master_ip))
                        if abs(applied) >= 0.001:
                            self.on_event("info", "Clock corrected by %+.3f ms (now within %+.3f ms)"
                                          % (applied * 1000, offset * 1000))
                        elif self.syncs % 15 == 0:
                            self.on_event("info", "In sync: offset %+.3f ms, round trip %.2f ms"
                                          % (offset * 1000, delay * 1000))
                        self.on_state({"connected": True, "offset_ms": offset * 1000,
                                       "delay_ms": delay * 1000, "syncs": self.syncs,
                                       "last_sync": time.time(), "applied_ms": applied * 1000})
                        if self.control_port is not None:
                            self._send_control({"t": "report", "name": socket.gethostname(),
                                                "offset_ms": offset * 1000,
                                                "delay_ms": delay * 1000})
            finally:
                sock.close()
            self._stop.wait(self.interval)

    def _send_control(self, msg):
        if self.control_port is None or not self.master_ip:
            return
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(protocol.encode(msg), (self.master_ip, self.control_port))
        except OSError:
            pass