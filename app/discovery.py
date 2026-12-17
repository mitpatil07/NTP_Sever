"""Find the master PC: UDP broadcast first, then a unicast scan of the /24 subnet."""
import socket
import time

from . import protocol
from .config import CONTROL_PORT
from .system import subnet_hosts_and_broadcast


def find_masters(local_ips, control_port=CONTROL_PORT, wait=1.5, scan_wait=2.5):
    found = {}
    msg = protocol.encode({"t": "discover"})
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 0))
        sock.settimeout(0.2)

        def send(targets):
            for t in targets:
                try:
                    sock.sendto(msg, (t, control_port))
                except OSError:
                    pass

        def collect(seconds):
            end = time.time() + seconds
            while time.time() < end:
                try:
                    data, addr = sock.recvfrom(2048)
                except (socket.timeout, ConnectionResetError):
                    continue
                except OSError:
                    return
                reply = protocol.decode(data)
                if reply and reply.get("t") == "master":
                    found[addr[0]] = {"ip": addr[0],
                                      "name": str(reply.get("name", addr[0])),
                                      "ntp_port": int(reply.get("ntp_port", 0) or 0)}

        broadcasts = ["255.255.255.255"]
        hosts = []
        for ip in local_ips:
            try:
                h, b = subnet_hosts_and_broadcast(ip)
            except ValueError:
                continue
            hosts += h
            broadcasts.append(b)
        send(broadcasts)
        collect(wait)
        if not found and hosts:             # broadcast blocked? ask every host directly
            send(hosts)
            collect(scan_wait)
    finally:
        sock.close()
    return list(found.values())
