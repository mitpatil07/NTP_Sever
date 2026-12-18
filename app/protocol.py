"""Real NTP v4 packets (so standard NTP tools can also query the master) plus
the small JSON messages used for discovery and client reports."""
import json
import struct

NTP_EPOCH = 2208988800
_ERA = 1 << 32
_APP_ID = "ntpsm"

class ProtocolError(Exception):
    pass

# ---- timestamps -------------------------------------------------------------
def to_ntp(unix_time):
    n = unix_time + NTP_EPOCH
    sec = int(n)
    frac = int((n - sec) * _ERA)
    return struct.pack("!II", sec & 0xFFFFFFFF, frac & 0xFFFFFFFF)

def from_ntp(ts, reference_unix):
    sec, frac = struct.unpack("!II", ts)
    era = round((reference_unix + NTP_EPOCH - sec) / _ERA)
    return sec + era * _ERA - NTP_EPOCH + frac / _ERA

# ---- NTP packets ------------------------------------------------------------
def build_request(t1):
    pkt = bytearray(48)
    pkt[0] = (4 << 3) | 3          
    pkt[40:48] = to_ntp(t1)
    return bytes(pkt)

def build_response(request, t2):
    """Server reply with receive time filled in; call stamp_transmit() last."""
    vn = (request[0] >> 3) & 7
    if vn < 1 or vn > 4:
        vn = 4
    pkt = bytearray(48)
    pkt[0] = (vn << 3) | 4         # mode 4 (server)
    pkt[1] = 1                     # stratum 1: this PC is the time source
    pkt[2] = request[2]
    pkt[3] = 0xEC                  # precision 2^-20 s
    pkt[8:12] = struct.pack("!I", 0x00000010)
    pkt[12:16] = b"LOCL"
    pkt[24:32] = request[40:48]    # echo client's transmit time
    pkt[32:40] = to_ntp(t2)
    return pkt


def stamp_transmit(pkt, t3):
    ts = to_ntp(t3)
    pkt[16:24] = ts
    pkt[40:48] = ts


def parse_response(data, request, t4):
    """Return (t2, t3) from a server reply or raise ProtocolError."""
    if len(data) < 48:
        raise ProtocolError("short NTP reply")
    if data[0] & 7 != 4:
        raise ProtocolError("not a server reply")
    if data[1] == 0 or data[1] > 15:
        raise ProtocolError("master clock not usable (stratum %d)" % data[1])
    if data[24:32] != request[40:48]:
        raise ProtocolError("stale reply")
    return from_ntp(data[32:40], t4), from_ntp(data[40:48], t4)


def offset_and_delay(t1, t2, t3, t4):
    """Classic NTP maths. offset > 0 means the master is ahead of this PC."""
    return ((t2 - t1) + (t3 - t4)) / 2.0, max(0.0, (t4 - t1) - (t3 - t2))


# ---- control messages -------------------------------------------------------
def encode(msg):
    if not isinstance(msg, dict):
        raise TypeError("control message must be a dictionary")
    return json.dumps(dict(msg, app=_APP_ID, v=1),
                      separators=(",", ":")).encode("utf-8")


def decode(data):
    try:
        msg = json.loads(data.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(msg, dict):
        return None
    if msg.get("app") != _APP_ID or msg.get("v") != 1:
        return None
    return msg
