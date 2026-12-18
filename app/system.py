"""Windows helpers: admin check, firewall, Windows Time service, IPs, settings."""
import ctypes
import ipaddress
import json
import os
import socket
import subprocess
import sys

from .config import APP_NAME

IS_WINDOWS = os.name == "nt"
FIREWALL_RULE = "NTP Sync Manager"

def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False

def run_cmd(command, timeout=20):
    """Run a command; returns (returncode, output). Never raises on failure."""
    if not IS_WINDOWS:
        return 1, "Windows only"
    try:
        p = subprocess.run(command, shell=False, capture_output=True, text=True,
                           timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)

def relaunch_as_admin():
    """Restart this program with a UAC prompt. True if the request was accepted."""
    if not IS_WINDOWS:
        return False
    if getattr(sys, "frozen", False):
        exe, args = sys.executable, sys.argv[1:]
    else:
        exe, args = sys.executable, [os.path.abspath(sys.argv[0])] + sys.argv[1:]
    params = " ".join('"%s"' % a for a in args)
    try:
        return ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1) > 32
    except Exception:
        return False

# ---- network ----------------------------------------------------------------
def local_ipv4_addresses():
    """LAN addresses of this PC, best guess first."""
    found = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 80))        # no packet is sent
        found.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = item[4][0]
            if ip not in found:
                found.append(ip)
    except OSError:
        pass
    return [ip for ip in found
            if not ip.startswith(("127.", "169.254.", "0."))] or ["127.0.0.1"]

def subnet_hosts_and_broadcast(ip):
    """Assume a /24 network: every host address plus the broadcast address."""
    net = ipaddress.ip_network(ip + "/24", strict=False)
    return [str(h) for h in net.hosts() if str(h) != ip], str(net.broadcast_address)

def ensure_firewall():
    """Allow this program inbound UDP from the local subnet (all profiles)."""
    if not IS_WINDOWS:
        return
    program = sys.executable
    run_cmd(["netsh", "advfirewall", "firewall", "delete", "rule",
             "name=%s" % FIREWALL_RULE])
    rc, out = run_cmd([
        "netsh", "advfirewall", "firewall", "add", "rule",
        "name=%s" % FIREWALL_RULE,
        "dir=in", "action=allow", "program=%s" % program,
        "protocol=UDP", "remoteip=localsubnet", "profile=any", "enable=yes"])
    if rc != 0:
        raise RuntimeError(out or "could not add firewall rule")

# ---- Windows Time service ---------------------------------------------------
def w32time_running():
    rc, out = run_cmd(["sc", "query", "w32time"])
    return rc == 0 and "RUNNING" in out

def stop_w32time():
    run_cmd(["sc", "stop", "w32time"], timeout=30)

def start_w32time():
    run_cmd(["sc", "start", "w32time"], timeout=30)

# ---- settings ---------------------------------------------------------------
def _settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, APP_NAME.replace(" ", ""))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "settings.json")

def load_settings():
    try:
        with open(_settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def save_settings(data):
    try:
        path = _settings_path()
        temp_path = path + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, path)
        return True
    except (OSError, TypeError, ValueError):
        try:
            if "temp_path" in locals():
                os.remove(temp_path)
        except OSError:
            pass
        return False