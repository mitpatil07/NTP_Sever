"""Public UDP relay for masters and clients behind separate networks."""
import argparse
import collections
import socket
import threading
import time

from . import protocol
from .config import (CONTROL_PORT, NTP_PORT, RELAY_MASTER_TIMEOUT_S)


class UDPRelay:
    def __init__(self, ntp_port=NTP_PORT, control_port=CONTROL_PORT,
                 bind_host="0.0.0.0", token=None):
        self.ntp_port = ntp_port
        self.control_port = control_port
        self.bind_host = bind_host
        self.token = token
        self.running = False
        self._ntp = None
        self._control = None
        self._threads = []
        self._lock = threading.RLock()
        self._master = None
        self._pending = collections.defaultdict(collections.deque)
        self._last_expire = 0.0

    def start(self):
        self._ntp = self._udp_socket(self.ntp_port)
        try:
            self._control = self._udp_socket(self.control_port)
        except OSError:
            self._ntp.close()
            raise
        self.running = True
        for target in (self._ntp_loop, self._control_loop):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self._threads.append(thread)

    def _udp_socket(self, port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind_host, port))
        sock.settimeout(0.5)
        return sock

    def stop(self):
        self.running = False
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=2)
        for sock in (self._ntp, self._control):
            if sock:
                sock.close()
        self._threads = []
        with self._lock:
            self._master = None
            self._pending.clear()

    def _ntp_loop(self):
        while self.running:
            try:
                data, addr = self._ntp.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break

            msg = protocol.decode(data)
            if msg and msg.get("t") == "relay-register":
                self._register(msg, addr, "ntp")
                continue

            if len(data) >= 48 and (data[0] & 7) == 4:
                key = data[24:32]
                with self._lock:
                    master = self._master
                    endpoint = master["ntp_endpoint"] if master else None
                    pending = self._pending.get(key)
                    client_endpoint = pending.popleft() if pending else None
                    if pending is not None and not pending:
                        del self._pending[key]
                if endpoint and addr[0] == endpoint[0]:
                    if client_endpoint:
                        try:
                            self._ntp.sendto(data, client_endpoint)
                        except OSError:
                            pass
                continue

            if len(data) >= 48 and (data[0] & 7) == 3:
                with self._lock:
                    master = self._master
                    endpoint = master["ntp_endpoint"] if master else None
                if endpoint:
                    key = data[40:48]
                    with self._lock:
                        self._pending[key].append(addr)
                    try:
                        self._ntp.sendto(data, endpoint)
                    except OSError:
                        pass

    def _control_loop(self):
        while self.running:
            try:
                data, addr = self._control.recvfrom(2048)
            except socket.timeout:
                pass
            except OSError:
                break
            else:
                msg = protocol.decode(data)
                if msg:
                    self._handle_control(msg, addr)

            now = time.monotonic()
            if now - self._last_expire >= 1:
                self._expire()
                self._last_expire = now

    def _handle_control(self, msg, addr):
        kind = msg.get("t")
        if kind == "relay-register":
            self._register(msg, addr, "control")
            return

        with self._lock:
            master = self._master
            control_endpoint = master["control_endpoint"] if master else None

        if kind == "discover":
            with self._lock:
                master = self._master
            if master and master["ntp_endpoint"]:
                reply = protocol.encode({
                    "t": "master",
                    "name": master["name"],
                    "ntp_port": self.ntp_port,
                })
                try:
                    self._control.sendto(reply, addr)
                except OSError:
                    pass
            return

        if kind in ("report", "bye") and control_endpoint:
            forwarded = dict(msg)
            forwarded["relay_client_ip"] = addr[0]
            try:
                self._control.sendto(protocol.encode(forwarded), control_endpoint)
            except OSError:
                pass

    def _register(self, msg, addr, channel):
        if self.token is not None and msg.get("token") != self.token:
            return
        if msg.get("channel") != channel:
            return
        name = str(msg.get("name", addr[0]))[:60]
        ntp_port = msg.get("ntp_port")
        if (isinstance(ntp_port, bool) or not isinstance(ntp_port, int) or
                not 1 <= ntp_port <= 65535):
            return
        with self._lock:
            if self._master is None:
                self._master = {"name": name, "ntp_port": ntp_port,
                                "ntp_endpoint": None, "control_endpoint": None,
                                "expires": time.monotonic()}
            master = self._master
            master["name"] = name
            master["ntp_port"] = ntp_port
            master["expires"] = time.monotonic()
            if channel == "ntp":
                master["ntp_endpoint"] = addr
            else:
                master["control_endpoint"] = addr

    def _expire(self):
        with self._lock:
            master = self._master
            expired = (master is not None and
                       time.monotonic() - master["expires"] >
                       RELAY_MASTER_TIMEOUT_S)
            if expired:
                self._master = None
                self._pending.clear()


def main():
    parser = argparse.ArgumentParser(description="NTP Sync Manager UDP relay")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--ntp-port", type=int, default=NTP_PORT)
    parser.add_argument("--control-port", type=int, default=CONTROL_PORT)
    parser.add_argument("--token", default=None)
    args = parser.parse_args()
    relay = UDPRelay(args.ntp_port, args.control_port, args.bind, args.token)
    relay.start()
    print("Relay started: NTP UDP %d, control UDP %d" %
          (args.ntp_port, args.control_port))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        relay.stop()


if __name__ == "__main__":
    main()
