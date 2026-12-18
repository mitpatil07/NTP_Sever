"""Master PC: NTP time server + discovery/report listener + client registry."""
import socket
import threading
import time
import math

from . import protocol
from .config import (CLIENT_TIMEOUT_S, CONTROL_PORT, NTP_PORT,
                     RELAY_REGISTER_INTERVAL_S)

def _no_conn_reset(sock):
    """Windows raises WSAECONNRESET on UDP sockets after ICMP errors; turn that off."""
    try:
        sock.ioctl(socket.SIO_UDP_CONNRESET, False)   # type: ignore[attr-defined]
    except (AttributeError, OSError, ValueError):
        pass


class MasterServer:
    def __init__(self, clock, on_event=None, ntp_port=NTP_PORT,
                 control_port=CONTROL_PORT, bind_host="", relay_host=None,
                 relay_port=CONTROL_PORT, relay_token=None,
                 relay_ntp_port=NTP_PORT):
        self.clock = clock
        self.on_event = on_event or (lambda level, msg: None)
        self.ntp_port = ntp_port
        self.control_port = control_port
        self.bind_host = bind_host
        self.relay_host = relay_host
        self.relay_port = relay_port
        self.relay_ntp_port = relay_ntp_port
        self.relay_token = relay_token
        self.requests = 0
        self.running = False
        self._clients = {}
        self._lock = threading.Lock()
        self._threads = []
        self._ntp = self._ctl = None

    # -- lifecycle -------------------------------------------------------------
    def start(self):
        """Bind sockets now (raises OSError if a port is busy), then serve."""
        self._ntp = self._udp(self.ntp_port)
        try:
            self._ctl = self._udp(self.control_port, broadcast=True)
        except OSError:
            self._ntp.close()
            raise
        self.running = True
        for target in (self._ntp_loop, self._control_loop):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)

    def _udp(self, port, broadcast=False):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if broadcast:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.bind((self.bind_host, port))
        except OSError:
            s.close()
            raise
        s.settimeout(0.5)
        _no_conn_reset(s)
        return s

    def stop(self):
        self.running = False
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2)
        for s in (self._ntp, self._ctl):
            if s:
                s.close()
        self._threads = []
        with self._lock:
            self._clients.clear()

    # -- registry ----------------------------------------------------------------
    def _touch(self, ip, name=None, offset_ms=None, delay_ms=None):
        now = time.time()
        new = False
        with self._lock:
            c = self._clients.get(ip)
            if c is None:
                c = self._clients[ip] = {"name": name or ip, "ip": ip,
                                         "offset_ms": None, "delay_ms": None,
                                         "first_seen": now}
                new = True
            if name:
                c["name"] = name
            if offset_ms is not None:
                c["offset_ms"] = offset_ms
                c["delay_ms"] = delay_ms
            c["last_seen"] = now
            label = c["name"]
        if new:
            self.on_event("ok", "Client connected: %s" % (ip if label == ip else "%s (%s)" % (label, ip)))

    def _expire(self):
        now = time.time()
        gone = []
        with self._lock:
            for ip in list(self._clients):
                if now - self._clients[ip]["last_seen"] > CLIENT_TIMEOUT_S:
                    gone.append(self._clients.pop(ip))
        for c in gone:
            self.on_event("warn", "Client lost (no signal): %s (%s)" % (c["name"], c["ip"]))

    def snapshot(self):
        now = time.time()
        with self._lock:
            rows = [dict(c, age=now - c["last_seen"]) for c in self._clients.values()]
        return sorted(rows, key=lambda r: r["ip"])

    # -- threads -------------------------------------------------------------------
    def _ntp_loop(self):
        sock, clock = self._ntp, self.clock
        last_relay_register = 0.0
        while self.running:
            now = time.time()
            if (self.relay_host and
                    now - last_relay_register >= RELAY_REGISTER_INTERVAL_S):
                try:
                    sock.sendto(protocol.encode({
                        "t": "relay-register",
                        "channel": "ntp",
                        "name": socket.gethostname(),
                        "ntp_port": self.ntp_port,
                        "token": self.relay_token,
                    }), (self.relay_host, self.relay_ntp_port))
                    last_relay_register = now
                except OSError:
                    pass
            try:
                data, addr = sock.recvfrom(512)
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue
            except OSError:
                break
            t2 = clock.now()
            if len(data) < 48 or (data[0] & 7) != 3:
                continue
            pkt = protocol.build_response(data, t2)
            protocol.stamp_transmit(pkt, clock.now())
            try:
                sock.sendto(bytes(pkt), addr)
            except OSError:
                continue
            self.requests += 1
            self._touch(addr[0])

    def _control_loop(self):
        sock = self._ctl
        last_expire = time.time()
        last_relay_register = 0.0
        while self.running:
            now = time.time()
            if (self.relay_host and
                    now - last_relay_register >= RELAY_REGISTER_INTERVAL_S):
                try:
                    sock.sendto(protocol.encode({
                        "t": "relay-register",
                        "channel": "control",
                        "name": socket.gethostname(),
                        "ntp_port": self.ntp_port,
                        "token": self.relay_token,
                    }), (self.relay_host, self.relay_port))
                    last_relay_register = now
                except OSError:
                    pass
            try:
                data, addr = sock.recvfrom(2048)
                msg = protocol.decode(data)
                if msg:
                    self._handle(sock, msg, addr)
            except socket.timeout:
                pass
            except ConnectionResetError:
                pass
            except OSError:
                break
            if time.time() - last_expire >= 1.0:
                last_expire = time.time()
                self._expire()

    def _handle(self, sock, msg, addr):
        kind = msg.get("t")
        if kind == "discover":
            reply = protocol.encode({"t": "master", "name": socket.gethostname(),
                                     "ntp_port": self.ntp_port})
            sock.sendto(reply, addr)
        elif kind == "report":
            def num(key):
                try:
                    value = float(msg[key])
                    return value if math.isfinite(value) else None
                except (KeyError, TypeError, ValueError):
                    return None
            relay_ip = msg.get("relay_client_ip")
            ip = str(relay_ip)[:45] if isinstance(relay_ip, str) and relay_ip else addr[0]
            self._touch(ip, str(msg.get("name", ""))[:60] or None,
                        num("offset_ms"), num("delay_ms"))
            sock.sendto(protocol.encode({"t": "ack"}), addr)
        elif kind == "bye":
            with self._lock:
                c = self._clients.pop(addr[0], None)
            if c:
                self.on_event("info", "Client disconnected: %s (%s)" % (c["name"], c["ip"]))